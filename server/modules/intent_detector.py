from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
import joblib
import json
import os
from dataclasses import dataclass
from pathlib import Path

from modules import intents


DEFAULT_MODEL_PATH = Path(
    os.getenv(
        "INTENT_MODEL_PATH",
        Path(__file__).resolve().parents[1] / "chroma_store" / "intent_model.pkl",
    )
)
PROJECT_ROOT = Path(__file__).resolve().parents[2]
MODEL_SELECTION_PATH = Path(
    os.getenv(
        "INTENT_MODEL_SELECTION_PATH",
        PROJECT_ROOT / "data" / "benchmark" / "intent_model_selection.json",
    )
)
BERT_CLASSIFIER_PATH = Path(
    os.getenv(
        "INTENT_BERT_CLASSIFIER_PATH",
        Path(__file__).resolve().parents[1] / "models" / "intent_bert_classifier.joblib",
    )
)

# 1. 7 Ana Intent İçin Sentetik Eğitim Verisi
data = {
    "query": [
        # 1. Mezuniyet Durumu Sorgula
        "Mezuniyetime kaç kredi kaldı?", "Mezun oluyor muyum?", "Hangi dersleri vermem gerekiyor mezuniyet için?", "Required ve core eksiklerimi hesapla", "Kaç SU kredim eksik?", "Ne zaman mezun olurum?",

        # 2. Ders Önerisi
        "Önümüzdeki dönem için ders önerir misin?", "NLP alanında hangi dersleri almalıyım?", "Bana kolay 5 tane ders programı yap", "Data science dersleri listele", "Ders programı oluşturmak istiyorum",

        # 3. Derse Çalışma Planı Önerisi
        "Data structures dersine nasıl çalışmalıyım?", "Machine learning dersini geçmek için tavsiyeler", "CS300 için çalışma planı yap", "Bu dersin sınavlarına nasıl hazırlanılır?", "Dersi A ile geçmek için ne yapmalıyım?",

        # 4. Major Seçme Önerisi
        "Hangi bölümü seçmeliyim?", "CS mi yoksa Endüstri mi yazmalıyım?", "Bilgisayar bilimleri seçmek mantıklı mı?", "Major seçimi konusunda kararsızım yardım et", "Hangi ana dal bana uygun?",

        # 5. Major'da Alanda Özelleşme Önerisi
        "CS seçtim ama NLP mi yoksa Security mi yönelmeliyim?", "Bilgisayar bilimlerinde data alanında uzmanlaşmak", "Yapay zeka alanında özelleşmek için ne yapmalıyım?", "Hangi alt dalı seçmeliyim?",

        # 6. Ders Ayrıntısı İsteği
        "CS 412 dersini kim veriyor?", "Yücel Saygın'ın dersi zor mu?", "Bu dersin syllabus'ı nedir?", "Bu dersi neden almalıyım, projeleri ağır mı?", "Hocanın notlandırması nasıl?", "Dersin içeriği ne?",

        # 7. Diğer (Fallback)
        "Merhaba nasılsın?", "Okulun yemekhanesi nerede?", "Şifremi unuttum", "Teşekkür ederim", "Bugün hava nasıl?", "Selam", "Sistemi kim yaptı?"
    ],
    "intent": [
        "mezuniyet_durumu", "mezuniyet_durumu", "mezuniyet_durumu", "mezuniyet_durumu", "mezuniyet_durumu", "mezuniyet_durumu",
        "ders_onerisi", "ders_onerisi", "ders_onerisi", "ders_onerisi", "ders_onerisi",
        "calisma_plani", "calisma_plani", "calisma_plani", "calisma_plani", "calisma_plani",
        "major_secimi", "major_secimi", "major_secimi", "major_secimi", "major_secimi",
        "alanda_ozellesme", "alanda_ozellesme", "alanda_ozellesme", "alanda_ozellesme",
        "ders_ayrintisi", "ders_ayrintisi", "ders_ayrintisi", "ders_ayrintisi", "ders_ayrintisi", "ders_ayrintisi",
        "diger", "diger", "diger", "diger", "diger", "diger", "diger"
    ]
}

class IntentDetector:
    def __init__(self, model_path=None):
        self.model_path = Path(model_path or DEFAULT_MODEL_PATH)
        self.pipeline = None
        self._load_or_train_model()

    def _load_or_train_model(self):
        if self.model_path.exists():
            self.pipeline = joblib.load(self.model_path)
        else:
            self.pipeline = Pipeline([
                ('tfidf', TfidfVectorizer(ngram_range=(1, 2))),
                ('clf', LogisticRegression(random_state=42, class_weight='balanced'))
            ])
            self.pipeline.fit(data['query'], data['intent'])
            self.model_path.parent.mkdir(parents=True, exist_ok=True)
            joblib.dump(self.pipeline, self.model_path)

    def predict_with_confidence(self, query, threshold=0.3):
        probs = self.pipeline.predict_proba([query])[0]
        max_prob = max(probs)
        predicted = self.pipeline.classes_[probs.argmax()]
        if max_prob < threshold:
            return "diger", float(max_prob)
        return predicted, float(max_prob)

    def predict(self, query, threshold=0.3):
        intent, _confidence = self.predict_with_confidence(query, threshold=threshold)
        return intent

class BenchmarkSelectedIntentDetector:
    """Use BERT only when the committed, reproducible benchmark selected it."""

    def __init__(self):
        self.baseline = IntentDetector()
        self._bert_encoder = None
        self._bert_bundle = None
        self.bert_enabled = self._selection_approved()

    def _selection_approved(self) -> bool:
        if not MODEL_SELECTION_PATH.exists() or not BERT_CLASSIFIER_PATH.exists():
            return False
        try:
            result = json.loads(MODEL_SELECTION_PATH.read_text(encoding="utf-8"))
            return bool(
                result.get("winner") == "bert"
                and result.get("bert_selected")
                and float(result["bert"]["macro_f1"]) > float(result["tfidf"]["macro_f1"])
            )
        except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError):
            return False

    def _load_bert(self):
        if self._bert_bundle is None:
            from sentence_transformers import SentenceTransformer

            self._bert_bundle = joblib.load(BERT_CLASSIFIER_PATH)
            self._bert_encoder = SentenceTransformer(self._bert_bundle["model_name"])
        return self._bert_encoder, self._bert_bundle["classifier"]

    def predict_with_confidence(self, query, threshold=0.3):
        if not self.bert_enabled:
            return self.baseline.predict_with_confidence(query, threshold=threshold)
        try:
            encoder, classifier = self._load_bert()
            embedding = encoder.encode(
                [query],
                normalize_embeddings=True,
                show_progress_bar=False,
            )
            probabilities = classifier.predict_proba(embedding)[0]
            probability = float(max(probabilities))
            predicted = classifier.classes_[probabilities.argmax()]
            if probability < threshold:
                return "diger", probability
            return str(predicted), probability
        except Exception:
            # A missing model cache or optional dependency must never take down chat routing.
            return self.baseline.predict_with_confidence(query, threshold=threshold)

    def predict(self, query, threshold=0.3):
        return self.predict_with_confidence(query, threshold=threshold)[0]


@dataclass(frozen=True)
class IntentDecision:
    """One routing decision from the statistical classifier.

    ``intent`` is canonical English; an abstention is ``intents.OTHER`` with ``confident=False``.
    ``confident`` is True only for the intent-v2 classifier at or above its dev-calibrated
    threshold -- the legacy classifier never claims confidence, so it keeps the historical
    guards-first routing order in main._resolve_intent.
    """

    intent: str
    confidence: float
    confident: bool
    source: str


INTENT_V2_ARTIFACT_PATH = Path(
    os.getenv(
        "INTENT_V2_CLASSIFIER_PATH",
        Path(__file__).resolve().parents[1] / "models" / "intent_v2_classifier.joblib",
    )
)
INTENT_V2_SELECTION_PATH = Path(
    os.getenv(
        "INTENT_V2_SELECTION_PATH",
        PROJECT_ROOT / "data" / "benchmark" / "intent_v2" / "model_selection.json",
    )
)


class IntentV2Classifier:
    """The intent-v2 benchmark winner, behind the same approval-gate idea as the legacy BERT.

    Active only when the committed selection file says the winner beat the shipped classifier
    on the frozen dev split and the artifact on disk was exported for that winner. Weights load
    lazily on the first routed question; any load or inference failure falls back to the legacy
    detector, so a missing model cache can never take routing down.
    """

    def __init__(self, artifact_path: Path | None = None, selection_path: Path | None = None):
        self.artifact_path = Path(artifact_path or INTENT_V2_ARTIFACT_PATH)
        self.selection_path = Path(selection_path or INTENT_V2_SELECTION_PATH)
        self._bundle = None
        self._encoder = None
        self.enabled = os.getenv("INTENT_V2_ENABLED", "1") != "0" and self._selection_approved()

    def _selection_approved(self) -> bool:
        if not self.selection_path.exists() or not self.artifact_path.exists():
            return False
        try:
            selection = json.loads(self.selection_path.read_text(encoding="utf-8"))
            return bool(selection.get("beats_shipped") and selection.get("winner"))
        except (OSError, ValueError, TypeError):
            return False

    def _load(self):
        if self._bundle is None:
            bundle = joblib.load(self.artifact_path)
            selection = json.loads(self.selection_path.read_text(encoding="utf-8"))
            expected = selection.get("winner")
            kind = bundle.get("kind")
            if not (
                (expected == "tfidf_lr" and kind == "tfidf_lr")
                or (expected.startswith("lr_") and kind == "encoder_lr")
            ):
                raise RuntimeError("intent-v2 artifact does not match the selected winner")
            if kind == "encoder_lr":
                from sentence_transformers import SentenceTransformer

                self._encoder = SentenceTransformer(bundle["encoder"], device="cpu")
            self._bundle = bundle
        return self._bundle

    def probabilities(self, query: str) -> dict[str, float]:
        import numpy as np

        bundle = self._load()
        if bundle["kind"] == "tfidf_lr":
            model = bundle["pipeline"]
            raw = model.predict_proba([query])[0]
            classes = list(model.classes_)
        else:
            vector = self._encoder.encode(
                [bundle["prefix"] + query], normalize_embeddings=True, show_progress_bar=False
            )
            model = bundle["classifier"]
            raw = model.predict_proba(vector)[0]
            classes = list(model.classes_)
        # Temperature scaling fitted on dev (NLL); keeps the argmax, fixes over-/under-confidence.
        logits = np.log(np.clip(raw, 1e-12, 1.0)) / float(bundle["temperature"])
        logits -= logits.max()
        scaled = np.exp(logits) / np.exp(logits).sum()
        return {label: float(p) for label, p in zip(classes, scaled)}

    def decide(self, query: str) -> IntentDecision:
        probabilities = self.probabilities(query)
        label = max(probabilities, key=probabilities.get)
        confidence = probabilities[label]
        if confidence >= float(self._bundle["threshold"]):
            return IntentDecision(intents.to_canonical(label), confidence, True, "intent_v2")
        return IntentDecision(intents.OTHER, confidence, False, "intent_v2")


# Singleton instances. Model weights remain lazy until the first routed question.
detector = BenchmarkSelectedIntentDetector()
intent_v2 = IntentV2Classifier()


def get_raw_intent_with_confidence(query: str) -> tuple[str, float]:
    """The *legacy* classifier's own label, untranslated.

    Only evaluation code should need this: the committed benchmark rows and the trained
    classifier both speak the historical Turkish vocabulary, and rewriting either would
    invalidate recorded measurements. It deliberately ignores intent-v2 so the frozen evaluation
    scripts keep reproducing. Application code wants `get_intent_decision` instead.
    """
    return detector.predict_with_confidence(query)


def _legacy_decision(query: str) -> IntentDecision:
    raw, confidence = detector.predict_with_confidence(query)
    return IntentDecision(intents.to_canonical(raw), float(confidence), False, "legacy")


def get_intent_decision(query: str) -> IntentDecision:
    """Routing decision: intent-v2 when approved and loadable, otherwise the legacy detector."""
    if intent_v2.enabled:
        try:
            return intent_v2.decide(query)
        except Exception:
            # Never let a model-cache or dependency problem take chat routing down.
            pass
    return _legacy_decision(query)


def get_intent(query: str) -> str:
    """Canonical English intent (see modules.intents)."""
    return get_intent_decision(query).intent


def get_intent_with_confidence(query: str) -> tuple[str, float]:
    """Canonical English intent plus the classifier's confidence."""
    decision = get_intent_decision(query)
    return decision.intent, decision.confidence
