from collections import Counter
from pathlib import Path

from pydantic import TypeAdapter

from .catalog import DATA_DIR
from .errors import field_error, invalid_fields, pointer
from .planning import StudyGraph
from .schemas import Dataset, DatasetId, Task, TaskKind, TopicId
from .views import PlacementQuestion, PlacementReport


class BankQuestion(PlacementQuestion):
    correct_option: int
    explanation: str

    def public_fields(self):
        return self.model_dump(exclude={"correct_option", "explanation"})


def load_placement_bank(datasets: dict[DatasetId, Dataset], data_dir: Path = DATA_DIR):
    questions = TypeAdapter(list[BankQuestion]).validate_json(
        (data_dir / "placement-questions.json").read_bytes()
    )
    known_topics = {topic.id for dataset in datasets.values() for topic in dataset.topics}
    if (
        {question.topic_id for question in questions} != known_topics
        or len({question.question_id for question in questions}) != len(questions)
        or any(
            not question.question_id
            or not question.prompt.strip()
            or not question.explanation.strip()
            or len({option.strip() for option in question.options}) != len(question.options)
            or any(not option.strip() for option in question.options)
            or not 0 <= question.correct_option < len(question.options)
            for question in questions
        )
    ):
        raise ValueError("Invalid placement questions, options or topic coverage")
    return {
        dataset_id: [question for question in questions if question.topic_id in dataset.initial_scores]
        for dataset_id, dataset in datasets.items()
    }


def percent(correct: int, total: int) -> int:
    # Floor the percentage so that an exact value below 70% never reaches mastery.
    return correct * 100 // total


def assess_placement(
    dataset: Dataset, questions: list[BankQuestion], answers: dict[str, int],
    budget: int, tasks: dict[tuple[TopicId, TaskKind], Task],
) -> PlacementReport:
    expected = {question.question_id: question for question in questions}
    issues = []
    for question_id, choice in answers.items():
        path = pointer(("answers", question_id))
        if question_id not in expected:
            issues.append(field_error(path, "unknown_question", "Вопрос отсутствует в этом тесте"))
        elif not 0 <= choice < len(expected[question_id].options):
            issues.append(field_error(path, "out_of_range", "Выберите один из вариантов ответа"))
    for question_id in expected.keys() - answers.keys():
        issues.append(field_error(pointer(("answers", question_id)), "required", "Ответьте на вопрос"))
    if issues:
        raise invalid_fields(*issues)

    totals = Counter(question.topic_id for question in questions)
    correct = Counter(
        question.topic_id for question in questions
        if answers[question.question_id] == question.correct_option
    )
    scores = {topic.id: percent(correct[topic.id], totals[topic.id]) for topic in dataset.topics}
    graph = StudyGraph(dataset.topics, scores)
    weak = set(graph.incomplete)
    total_minutes = graph.minutes(weak)
    return PlacementReport(
        correct=correct.total(),
        total=len(questions),
        score=percent(correct.total(), len(questions)),
        topics=[{
            "topic_id": topic.id, "title": topic.title, "correct": correct[topic.id],
            "total": totals[topic.id], "score": scores[topic.id],
        } for topic in dataset.topics],
        mistakes=[{
            **question.model_dump(),
            "selected_option": answers[question.question_id],
        } for question in questions if answers[question.question_id] != question.correct_option],
        steps=[{
            **step,
            "instructions": tasks[step["topic_id"], "lesson_check"].instructions,
        } for step in graph.steps(graph.order(weak))],
        total_minutes=total_minutes,
        shortfall_minutes=max(0, total_minutes - budget),
    )
