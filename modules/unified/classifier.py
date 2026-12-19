"""Safe, lazy adapter for the supplied experimental multi-category classifier."""

from hashlib import sha256
from importlib import metadata
from importlib.util import module_from_spec, spec_from_file_location
import json
import math
from pathlib import Path
import sys
from threading import Lock


MODEL_DIRECTORY = (
    Path(__file__).resolve().parents[2]
    / "local_models"
    / "mh_classifier_final_v1"
)
PREDICTOR_FILE = "mh_predict.py"
MODEL_ID = "mh-classifier-final-v1"
LABELS = ("anxiety", "bipolar", "depression", "ordinary", "schizophrenia")
MAX_TEXT_LENGTH = 4000
MIN_TEXT_WORDS = 15
MIN_TEXT_WORDS_MESSAGE = "Please enter at least 15 words for text analysis."
LIMITATIONS = (
    "Experimental text classification only; this is not a clinical diagnosis.",
    "Scores describe text-category output, not the probability that someone has a disorder.",
    "The supplied rules and model may misclassify text, including grief-related language.",
)

# Hashes pin the inspected source and model bundle. The predictor is Python code;
# verify it before importing or executing it. Safetensors are also checked so a
# changed bundle cannot silently replace the reviewed local artifacts.
TRUSTED_ARTIFACTS = {
    "mh_predict.py": "7b9661eec888bb8b392d359d176d68592da704acaa5d2ffc22c354224565f856",
    "info.json": "6f64e83170b18eb08b4097651943711d926e766e3fd0a339359e1b0025088f5d",
    "mentalbert/config.json": "9abae17f49b2f568aaf0303ddf52e5ce7c2f8c038831da93ebcc83221fefab86",
    "mentalbert/tokenizer_config.json": "e1c2a61a99bda00f6c55303a210b30e2f92dcf8b555e215812e2eb583e177ffd",
    "mentalbert/tokenizer.json": "8b79639ec74b46604e730f505186eaafb1006d2fd00f2c4930d168bb7f894680",
    "mentalbert/model.safetensors": "091c15fd3262bc7efdcff986d79f44f3d147492435941e7ae2e1c8d51c502096",
}


class InvalidUnifiedTextError(ValueError):
    """The submitted text is missing or outside the supported size limit."""


class UnifiedModelUnavailableError(RuntimeError):
    """The reviewed model bundle or compatible runtime is unavailable."""


def validate_text(text):
    if not isinstance(text, str) or not text.strip():
        raise InvalidUnifiedTextError("Enter text before running the assessment.")
    if len(text) > MAX_TEXT_LENGTH:
        raise InvalidUnifiedTextError(
            f"Text must contain at most {MAX_TEXT_LENGTH} characters."
        )


def meets_minimum_words(text):
    return sum(any(character.isalnum() for character in part) for part in text.split()) >= MIN_TEXT_WORDS


def _verify_bundle(model_directory):
    paths = {}
    for relative_path, expected_hash in TRUSTED_ARTIFACTS.items():
        path = Path(model_directory) / relative_path
        hasher = sha256()
        with path.open("rb") as artifact:
            for chunk in iter(lambda: artifact.read(1024 * 1024), b""):
                hasher.update(chunk)
        digest = hasher.hexdigest()
        if digest != expected_hash:
            raise UnifiedModelUnavailableError("The local model bundle failed verification.")
        paths[relative_path] = path

    info = json.loads(paths["info.json"].read_text(encoding="utf-8"))
    if (
        info.get("labels") != list(LABELS)
        or info.get("max_len") != 256
        or not isinstance(info.get("temperature"), (int, float))
        or isinstance(info.get("temperature"), bool)
        or not math.isfinite(info["temperature"])
        or info["temperature"] <= 0
    ):
        raise UnifiedModelUnavailableError("The local model metadata is incompatible.")

    config = json.loads(paths["mentalbert/config.json"].read_text(encoding="utf-8"))
    expected_id2label = {str(index): label for index, label in enumerate(LABELS)}
    if (
        config.get("model_type") != "bert"
        or config.get("num_labels", len(config.get("id2label", {}))) != len(LABELS)
        or config.get("id2label") != expected_id2label
        or config.get("label2id") != {label: index for index, label in enumerate(LABELS)}
        or config.get("max_position_embeddings", 0) < info["max_len"]
    ):
        raise UnifiedModelUnavailableError("The local model configuration is incompatible.")
    return paths, info, config


def _load_predictor_source(path):
    spec = spec_from_file_location("mindful_mh_predict_final_v1", path)
    if spec is None or spec.loader is None:
        raise UnifiedModelUnavailableError("The local predictor could not be loaded.")
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class UnifiedTextClassifier:
    def __init__(self, predictor):
        self.predictor = predictor

    def analyze(self, text):
        validate_text(text)
        try:
            prediction = self.predictor.predict(text)
            scores = prediction["scores"]
            if (
                prediction.get("label") not in LABELS
                or not isinstance(scores, dict)
                or set(scores) != set(LABELS)
                or any(
                    isinstance(score, bool)
                    or not isinstance(score, (int, float))
                    or not math.isfinite(score)
                    or not 0 <= score <= 1
                    for score in scores.values()
                )
                or not isinstance(prediction.get("title"), str)
                or not isinstance(prediction.get("unclear"), bool)
                or not isinstance(prediction.get("short_text_warning"), bool)
                or not isinstance(prediction.get("crisis_flag"), bool)
                or not isinstance(prediction.get("decided_by"), str)
            ):
                raise ValueError("Unexpected prediction structure.")

            # Do not return or persist the submitted text. Preserve the classifier's
            # category scores and its short-text, uncertainty, rule-source, and
            # crisis-term indicators for the UI to explain cautiously.
            return {
                "model_id": MODEL_ID,
                "label": prediction["label"],
                "title": prediction["title"],
                "scores": {label: scores[label] for label in LABELS},
                "unclear": prediction["unclear"],
                "short_text_warning": prediction["short_text_warning"],
                "decided_by": prediction["decided_by"],
                "crisis_flag": prediction["crisis_flag"],
                "limitations": list(LIMITATIONS),
            }
        except InvalidUnifiedTextError:
            raise
        except Exception:
            raise RuntimeError("The text could not be classified.") from None


def load_classifier(model_directory=MODEL_DIRECTORY):
    try:
        if sys.version_info[:2] != (3, 13):
            raise UnifiedModelUnavailableError("Use the verified Python 3.13 environment.")
        expected_versions = {
            "torch": "2.15.0+cpu",
            "transformers": "5.27.1",
            "safetensors": "0.8.0",
        }
        if any(metadata.version(package) != expected for package, expected in expected_versions.items()):
            raise UnifiedModelUnavailableError("The installed model dependencies are incompatible.")

        paths, info, _config = _verify_bundle(model_directory)
        import torch
        from transformers import AutoModelForSequenceClassification, AutoTokenizer

        model_folder = Path(model_directory) / "mentalbert"
        tokenizer = AutoTokenizer.from_pretrained(
            str(model_folder), local_files_only=True, trust_remote_code=False
        )
        model = AutoModelForSequenceClassification.from_pretrained(
            str(model_folder),
            local_files_only=True,
            trust_remote_code=False,
            use_safetensors=True,
        )
        if model.config.num_labels != len(LABELS):
            raise UnifiedModelUnavailableError("The model has an unexpected label count.")
        model.to("cpu")
        model.eval()

        predictor_module = _load_predictor_source(paths[PREDICTOR_FILE])
        predictor = predictor_module.Classifier(
            model=model,
            tok=tokenizer,
            labels=info["labels"],
            max_len=info["max_len"],
            temperature=float(info["temperature"]),
        )
        return UnifiedTextClassifier(predictor)
    except UnifiedModelUnavailableError:
        raise
    except Exception:
        raise UnifiedModelUnavailableError(
            "Unified text classification is temporarily unavailable."
        ) from None


_classifier = None
_classifier_lock = Lock()


def get_classifier():
    global _classifier
    with _classifier_lock:
        if _classifier is None:
            _classifier = load_classifier()
        return _classifier
