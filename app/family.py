"""Build shareable warnings from a scam category, without access to case material."""

from dataclasses import dataclass
from urllib.parse import urlencode

from app.i18n import catalogue
from app.languages import CODES, MIXES, VOICES, Language, TranslationCode, display_name
from app.models.schemas import ScamCategory, TranslationRequest, TranslationResult
from app.prompts.scenarios import ScenarioId

PRACTICE: dict[ScamCategory, ScenarioId] = {
    "digital_arrest": "digital_arrest",
    "upi_collect": "upi_collect",
    "kyc_phishing": "kyc_urgent",
    "job_scam": "job_scam",
}
FAMILY_LANGUAGES: dict[TranslationCode, str] = {
    **{code: display_name(lang) for lang, code in CODES.items()},
    "mr-IN": "मराठी · Marathi",
    "pa-IN": "ਪੰਜਾਬੀ · Punjabi",
    "od-IN": "ଓଡ଼ିଆ · Odia",
}

# These languages are available on family cards only. Keep safety instructions
# and reporting contacts independent of the translation service.
_CARD_LABELS: dict[TranslationCode, dict[str, str]] = {
    **{code: catalogue(lang) for lang, code in CODES.items()},
    "mr-IN": {
        "share": "कुटुंबासाठी सूचना",
        "fraud": "फसवणूक नोंदवा",
        "kyc_phishing": "बनावट केवायसी संदेश",
        "digital_arrest": "अटकेची धमकी",
        "upi_collect": "यूपीआय पेमेंट विनंती",
        "job_scam": "नोकरीची फसवणूक",
        "tip_kyc_phishing": "लिंक उघडू नका. थेट बँकेशी संपर्क करा. ओटीपी सांगू नका.",
        "tip_digital_arrest": "कॉल बंद करा. अधिकृत क्रमांकावरून खात्री करा.",
        "tip_upi_collect": "पैसे मिळवण्यासाठी पिन लागत नाही. अनोळखी विनंती नाकारा.",
        "tip_job_scam": "पैसे देऊ नका. नोकरीची खात्री थेट कंपनीशी संपर्क करून करा.",
    },
    "pa-IN": {
        "share": "ਪਰਿਵਾਰ ਲਈ ਚੇਤਾਵਨੀ",
        "fraud": "ਧੋਖਾਧੜੀ ਦੀ ਰਿਪੋਰਟ ਕਰੋ",
        "kyc_phishing": "ਨਕਲੀ ਕੇਵਾਈਸੀ ਸੁਨੇਹਾ",
        "digital_arrest": "ਗ੍ਰਿਫ਼ਤਾਰੀ ਦੀ ਧਮਕੀ",
        "upi_collect": "ਯੂਪੀਆਈ ਭੁਗਤਾਨ ਦੀ ਬੇਨਤੀ",
        "job_scam": "ਨੌਕਰੀ ਦੇ ਨਾਂ 'ਤੇ ਠੱਗੀ",
        "tip_kyc_phishing": "ਲਿੰਕ ਨਾ ਖੋਲ੍ਹੋ। ਸਿੱਧਾ ਬੈਂਕ ਨਾਲ ਸੰਪਰਕ ਕਰੋ। ਓਟੀਪੀ ਨਾ ਦੱਸੋ।",
        "tip_digital_arrest": "ਕਾਲ ਕੱਟੋ। ਅਧਿਕਾਰਤ ਨੰਬਰ ਰਾਹੀਂ ਪੁਸ਼ਟੀ ਕਰੋ।",
        "tip_upi_collect": "ਪੈਸੇ ਲੈਣ ਲਈ ਪਿੰਨ ਨਹੀਂ ਚਾਹੀਦਾ। ਅਣਜਾਣ ਬੇਨਤੀ ਰੱਦ ਕਰੋ।",
        "tip_job_scam": "ਪੈਸੇ ਨਾ ਦਿਓ। ਸਿੱਧਾ ਕੰਪਨੀ ਨਾਲ ਗੱਲ ਕਰਕੇ ਨੌਕਰੀ ਦੀ ਪੁਸ਼ਟੀ ਕਰੋ।",
    },
    "od-IN": {
        "share": "ପରିବାର ପାଇଁ ସତର୍କବାଣୀ",
        "fraud": "ଠକେଇ ରିପୋର୍ଟ କରନ୍ତୁ",
        "kyc_phishing": "ନକଲି କେୱାଇସି ବାର୍ତ୍ତା",
        "digital_arrest": "ଗିରଫ ଧମକ",
        "upi_collect": "ୟୁପିଆଇ ପେମେଣ୍ଟ ଅନୁରୋଧ",
        "job_scam": "ଚାକିରି ଠକେଇ",
        "tip_kyc_phishing": "ଲିଙ୍କ ଖୋଲନ୍ତୁ ନାହିଁ। ବ୍ୟାଙ୍କରେ ଯାଞ୍ଚ କରନ୍ତୁ। ଓଟିପି କୁହନ୍ତୁ ନାହିଁ।",
        "tip_digital_arrest": "କଲ୍ କାଟନ୍ତୁ। ସରକାରୀ ନମ୍ବରରେ ଯାଞ୍ଚ କରନ୍ତୁ।",
        "tip_upi_collect": "ଟଙ୍କା ପାଇବାକୁ ପିନ୍ ଦରକାର ନାହିଁ। ଅଜଣା ଅନୁରୋଧ ଅଗ୍ରାହ୍ୟ କରନ୍ତୁ।",
        "tip_job_scam": "ଟଙ୍କା ଦିଅନ୍ତୁ ନାହିଁ। କମ୍ପାନୀ ସହ ସିଧା ଯୋଗାଯୋଗ କରି ଯାଞ୍ଚ କରନ୍ତୁ।",
    },
}


@dataclass(frozen=True)
class Warning:
    """A stock warning with an optional translated description and fixed safety text."""

    category: ScamCategory
    language: Language
    translation: TranslationResult | None = None

    def __post_init__(self) -> None:
        if self.category not in PRACTICE:
            raise ValueError("No warning card for this category")

    @property
    def labels(self) -> dict[str, str]:
        """Match the title and contacts to the language on the card."""
        if self.translation:
            return _CARD_LABELS[self.translation.target_language_code]
        return catalogue(self.language)

    @property
    def description(self) -> str:
        """Use a native-language source even for an English-mix interface."""
        if self.translation:
            return self.translation.translated_text
        return catalogue(MIXES.get(self.language, self.language))["alert_" + self.category]

    def request(self, target: TranslationCode) -> TranslationRequest:
        """Translate a fixed description only, never a previous model response."""
        if self.translation:
            raise ValueError("Translate from the original card.")
        return TranslationRequest(
            input=self.description,
            source_language_code=VOICES[self.language],
            target_language_code=target,
        )

    @property
    def tip(self) -> str:
        """Append the prepared next step in the recipient's language."""
        return f"{self.description} {self.labels['tip_' + self.category]}"

    @property
    def message(self) -> str:
        """Build an inspectable WhatsApp draft with fixed contact details."""
        return (
            f"Kavach AI · {self.labels[self.category]}\n\n{self.tip}\n\n"
            f"{self.labels['fraud']} · 1930 · cybercrime.gov.in"
        )

    @property
    def whatsapp(self) -> str:
        """Open a draft without choosing a recipient or sending anything."""
        return "https://wa.me/?" + urlencode({"text": self.message})
