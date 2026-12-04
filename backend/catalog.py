from graphlib import CycleError, TopologicalSorter
from pathlib import Path

from pydantic import TypeAdapter

from .schemas import Dataset, DatasetId, Goal, Task, Topic

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
EXPERIMENT_INPUT_PATH = DATA_DIR / "experiment-profiles.json"
REPORT_PATH = ROOT / "experiments" / "results" / "report.json"
DATASET_IDS: tuple[DatasetId, ...] = ("base-a-d", "extended-a-e")


def read_experiment_inputs(source: Path) -> bytes:
    # Match the LF bytes stored in Git when an existing Windows checkout still has CRLF.
    return source.read_bytes().replace(b"\r\n", b"\n")


def graph_cycle(topics: list[Topic]) -> list[str]:
    graph = {topic.id: topic.prerequisite_ids for topic in topics}
    try:
        TopologicalSorter(graph).prepare()
    except CycleError as error:
        return error.args[1]
    return []


def sorted_goals(goals: list[Goal]) -> list[Goal]:
    return sorted(goals, key=lambda goal: goal.topic_id)


def load_datasets(data_dir: Path = DATA_DIR) -> dict[DatasetId, Dataset]:
    datasets = {}
    for dataset_id in DATASET_IDS:
        dataset = Dataset.model_validate_json((data_dir / f"{dataset_id}.json").read_bytes())
        topic_ids = {topic.id for topic in dataset.topics}
        goal_ids = {goal.topic_id for goal in dataset.default_goals}
        if (
            dataset.id != dataset_id
            or not topic_ids
            or len(topic_ids) != len(dataset.topics)
            or topic_ids != dataset.initial_scores.keys()
            or not goal_ids <= topic_ids
            or len(goal_ids) != len(dataset.default_goals)
            or any(
                len(set(topic.prerequisite_ids)) != len(topic.prerequisite_ids)
                or not set(topic.prerequisite_ids) <= topic_ids
                for topic in dataset.topics
            )
            or graph_cycle(dataset.topics)
        ):
            raise ValueError(f"Invalid preset graph, scores or goals: {dataset_id}")
        dataset.topics.sort(key=lambda topic: topic.id)
        dataset.default_goals = sorted_goals(dataset.default_goals)
        for topic in dataset.topics:
            topic.title = topic.title.strip()
            topic.prerequisite_ids.sort()
        datasets[dataset_id] = dataset
    return datasets


def load_tasks(datasets: dict[DatasetId, Dataset], data_dir: Path = DATA_DIR):
    tasks = TypeAdapter(list[Task]).validate_json((data_dir / "tasks.json").read_bytes())
    by_topic_kind = {(task.topic_id, task.kind): task for task in tasks}
    expected = {
        (topic.id, kind)
        for dataset in datasets.values()
        for topic in dataset.topics
        for kind in ("diagnostic", "lesson_check")
    }
    if (
        expected != by_topic_kind.keys()
        or len(by_topic_kind) != len(tasks)
        or len({task.task_id for task in tasks}) != len(tasks)
        or any(
            not task.task_id or not task.prompt or not task.explanation
            or task.answer != task.answer.strip()
            or (task.instructions is None) != (task.kind == "diagnostic")
            or task.instructions == ""
            for task in tasks
        )
    ):
        raise ValueError("Every preset topic needs a diagnostic and a lesson check with unique IDs")
    return by_topic_kind
