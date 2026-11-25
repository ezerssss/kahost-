import json
import os
import re

FOLDER = "quizzes"


def path_of(quiz_id):
    return os.path.join(FOLDER, f"{quiz_id}.json")


def id_of(title):
    return re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")


def is_valid_question(question):
    options = question["options"]

    return (
        isinstance(question["text"], str)
        and question["text"].strip() != ""
        and isinstance(options, list)
        and len(options) == 4
        and all(isinstance(o, str) and o.strip() != "" for o in options)
        and question["answer"] in [0, 1, 2, 3]
    )


def is_valid_quiz(quiz):
    return (
        isinstance(quiz["title"], str)
        and id_of(quiz["title"]) != ""
        and isinstance(quiz["questions"], list)
        and len(quiz["questions"]) > 0
        and all(is_valid_question(q) for q in quiz["questions"])
    )


def save_quiz(quiz):
    quiz_id = id_of(quiz["title"])

    with open(path_of(quiz_id), "w") as f:
        json.dump(quiz, f, indent=2)

    return quiz_id


def load_quiz(quiz_id):
    with open(path_of(quiz_id)) as f:
        return json.load(f)


def quiz_exists(quiz_id):
    return id_of(quiz_id) == quiz_id and os.path.exists(path_of(quiz_id))


def list_quizzes():
    summaries = []

    for name in sorted(os.listdir(FOLDER)):
        if name.endswith(".json"):
            quiz = load_quiz(name[:-5])
            summaries.append(
                {
                    "id": name[:-5],
                    "title": quiz["title"],
                    "questions": len(quiz["questions"]),
                }
            )

    return summaries
