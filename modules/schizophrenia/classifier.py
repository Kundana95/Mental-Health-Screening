
from pathlib import Path
from threading import Lock
import logging

MODEL_DIRECTORY = (
    Path(__file__).resolve().parents[2]
    / "local_models"
    / "mentalbert_v6"
)

MODEL_ID = "mentalbert-v6"
MAX_TEXT_LENGTH = 4000

CATEGORIES = {
    0: "general_community",
    1: "schizophrenia_community",
}

LIMITATIONS = (
    "Experimental MentalBERT V6 text classification.",
    "This result is not a clinical diagnosis.",
    "Neither category establishes or rules out schizophrenia.",
)

logger = logging.getLogger(__name__)


class InvalidTextError(ValueError):
    pass


class ModelsUnavailableError(RuntimeError):
    pass


def validate_text(text):
    if not isinstance(text, str) or not text.strip():
        raise InvalidTextError("Enter non-empty text to analyze.")

    if len(text) > MAX_TEXT_LENGTH:
        raise InvalidTextError(
            f"Text must contain at most {MAX_TEXT_LENGTH} characters."
        )


class MentalBERTClassifier:

    def __init__(self, tokenizer, model):
        self.tokenizer = tokenizer
        self.model = model

    def analyze(self, text):
        import torch

        validate_text(text)

        inputs = self.tokenizer(
            text,
            return_tensors="pt",
            truncation=False,
            verbose=False,
        )

        max_tokens = min(
            512,
            self.model.config.max_position_embeddings
        )

        if inputs["input_ids"].shape[1] > max_tokens:
            raise InvalidTextError(
                "Please shorten your paragraph to fit the model token limit."
            )

        with torch.inference_mode():
            outputs = self.model(**inputs)
            scores = torch.softmax(outputs.logits, dim=1)[0]

        label = int(torch.argmax(scores).item())

        return {
            "category": CATEGORIES[label],
            "model_id": MODEL_ID,
            "limitations": list(LIMITATIONS),
        }


def load_classifier(model_directory=MODEL_DIRECTORY):

    try:
        from transformers import (
            AutoTokenizer,
            AutoModelForSequenceClassification,
        )

        print("Loading MentalBERT V6...")

        tokenizer = AutoTokenizer.from_pretrained(
            str(model_directory),
            local_files_only=True,
            trust_remote_code=False,
        )

        model = AutoModelForSequenceClassification.from_pretrained(
            str(model_directory),
            local_files_only=True,
            trust_remote_code=False,
            use_safetensors=True,
        )

        if model.config.num_labels != 2:
            raise ValueError("Unexpected model label count.")

        model.to("cpu")
        model.eval()

        print("MentalBERT V6 loaded successfully!")

        return MentalBERTClassifier(tokenizer, model)

    except Exception:
        logger.exception("MentalBERT V6 model loading failed")

        raise ModelsUnavailableError(
            "Text classification is temporarily unavailable."
        ) from None


_classifier = None
_classifier_lock = Lock()


def get_classifier():
    global _classifier

    with _classifier_lock:
        if _classifier is None:
            _classifier = load_classifier()

        return _classifier

