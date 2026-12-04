from .schemas import MASTERY_THRESHOLD, Score, ScoreMap, Topic


def mastered(score: Score) -> bool:
    return score is not None and score >= MASTERY_THRESHOLD


def recommend(topics: list[Topic], scores: ScoreMap, remaining: int) -> dict:
    statuses = []
    eligible = []
    diagnostic = []
    open_but_expensive = False
    for topic in sorted(topics, key=lambda item: item.id):
        score = scores[topic.id]
        missing = sorted(prereq for prereq in topic.prerequisite_ids if not mastered(scores[prereq]))
        extra = max(0, topic.duration_minutes - remaining)
        blockers = []
        if mastered(score):
            blockers.append("mastered")
        else:
            if score is None:
                diagnostic.append(topic.id)
                blockers.append("diagnostic_required")
            if missing:
                blockers.append("missing_prerequisites")
            if extra:
                blockers.append("over_budget")
            if score is not None and not missing and extra:
                open_but_expensive = True
        if not blockers:
            eligible.append((score, topic.duration_minutes, topic.id))
        statuses.append({
            "topic_id": topic.id,
            "score": score,
            "mastered": mastered(score),
            "lesson_available": not blockers,
            "blockers": blockers,
            "missing_prerequisite_ids": missing,
            "extra_minutes": extra,
        })

    eligible_ids = [topic_id for _, _, topic_id in sorted(eligible)]
    if eligible_ids:
        status = "available"
    elif all(item["mastered"] for item in statuses):
        status = "all_mastered"
    elif diagnostic:
        status = "diagnostic_needed"
    elif open_but_expensive:
        status = "insufficient_budget"
    else:
        status = "prerequisites_unmet"
    return {
        "topic_id": eligible_ids[0] if eligible_ids else None,
        "status": status,
        "eligible_topic_ids": eligible_ids,
        "diagnostic_topic_ids": diagnostic,
        "topic_statuses": statuses,
    }
