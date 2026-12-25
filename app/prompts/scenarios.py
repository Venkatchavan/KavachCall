"""Fictional practice situations, language settings, and family safety cards."""

from dataclasses import dataclass
from typing import Literal

ScenarioId = Literal["digital_arrest", "upi_collect", "kyc_urgent"]
DrillLanguage = Literal["Hinglish", "Kanglish", "Hindi", "Kannada", "Tamil", "English"]
VoiceCode = Literal["hi-IN", "kn-IN", "ta-IN", "en-IN"]
Tactic = Literal["Urgency", "Authority", "Fear"]


@dataclass(frozen=True)
class Scenario:
    """One role-play setting with a localized starting situation and tactic labels."""

    persona: str
    tactics: tuple[Tactic, ...]
    opening_tactics: tuple[Tactic, ...]
    openings: dict[DrillLanguage, str]


@dataclass(frozen=True)
class Language:
    """Writing and speech conventions for one drill language."""

    voice: VoiceCode
    script: str
    style: str
    practice_label: str
    family_card: str


SCENARIOS: dict[ScenarioId, Scenario] = {
    "digital_arrest": Scenario(
        persona=(
            "A fictional police or CBI impersonator claiming a parcel of illegal goods was seized."
        ),
        tactics=("Authority", "Fear", "Urgency"),
        opening_tactics=("Authority", "Fear"),
        openings={
            "English": (
                "A supposed CBI officer says a parcel in your name contained illegal goods "
                "and threatens arrest. How do you respond?"
            ),
            "Hindi": (
                "एक नकली सीबीआई अधिकारी आपके नाम के पार्सल में अवैध सामान मिलने पर "
                "गिरफ़्तारी की धमकी देता है। आप क्या कहेंगे?"
            ),
            "Kannada": (
                "ನಕಲಿ ಸಿಬಿಐ ಅಧಿಕಾರಿ ನಿಮ್ಮ ಹೆಸರಿನ ಪಾರ್ಸೆಲ್‌ನಲ್ಲಿ ಅಕ್ರಮ ವಸ್ತುಗಳು ಸಿಕ್ಕಿವೆ "
                "ಎಂದು ಬಂಧನದ ಬೆದರಿಕೆ ಹಾಕುತ್ತಾರೆ. ನಿಮ್ಮ ಉತ್ತರವೇನು?"
            ),
            "Tamil": (
                "உங்கள் பெயரில் வந்த பார்சலில் சட்டவிரோதப் பொருட்கள் இருந்ததாகச் சொல்லி "
                "ஒரு போலி சிபிஐ அதிகாரி கைது செய்வதாக மிரட்டுகிறார். உங்கள் பதில் என்ன?"
            ),
            "Hinglish": (
                "एक fake CBI officer आपके नाम के parcel में illegal सामान मिलने पर "
                "arrest की धमकी देता है। आपका जवाब क्या होगा?"
            ),
            "Kanglish": (
                "ಒಬ್ಬ fake CBI officer ನಿಮ್ಮ ಹೆಸರಿನ parcel ನಲ್ಲಿ illegal ವಸ್ತು ಸಿಕ್ಕಿದೆ "
                "ಎಂದು arrest ಮಾಡುವ ಬೆದರಿಕೆ ಹಾಕುತ್ತಾರೆ. ನಿಮ್ಮ reply ಏನು?"
            ),
        },
    ),
    "upi_collect": Scenario(
        persona=(
            "A fictional OLX buyer misrepresenting a QR or UPI collect request as incoming money."
        ),
        tactics=("Urgency", "Fear"),
        opening_tactics=("Urgency",),
        openings={
            "English": (
                "An OLX buyer in a hurry claims a QR code or UPI collect request will let "
                "you receive payment. What do you do?"
            ),
            "Hindi": (
                "ओएलएक्स का एक खरीदार जल्दी में है। उसका दावा है कि क्यूआर कोड या यूपीआई "
                "कलेक्ट अनुरोध से आपको पैसे मिलेंगे। आप क्या करेंगे?"
            ),
            "Kannada": (
                "ಓಎಲ್‌ಎಕ್ಸ್ ಖರೀದಿದಾರರು ಅವಸರದಲ್ಲಿದ್ದಾರೆ. ಕ್ಯೂಆರ್ ಕೋಡ್ ಅಥವಾ ಯುಪಿಐ ಕಲೆಕ್ಟ್ "
                "ವಿನಂತಿಯಿಂದ ನಿಮಗೆ ಹಣ ಬರುತ್ತದೆ ಎನ್ನುತ್ತಾರೆ. ನೀವು ಏನು ಮಾಡುತ್ತೀರಿ?"
            ),
            "Tamil": (
                "அவசரத்தில் இருக்கும் ஓஎல்எக்ஸ் வாங்குபவர், கியூஆர் குறியீடு அல்லது "
                "யுபிஐ கலெக்ட் கோரிக்கை மூலம் உங்களுக்குப் பணம் வரும் என்கிறார். என்ன "
                "செய்வீர்கள்?"
            ),
            "Hinglish": (
                "एक OLX buyer जल्दी में है। उसका दावा है कि QR code या UPI collect "
                "request से आपको पैसे मिलेंगे। आप क्या करेंगे?"
            ),
            "Kanglish": (
                "ಒಬ್ಬ OLX buyer ಅವಸರದಲ್ಲಿದ್ದಾರೆ. QR code ಅಥವಾ UPI collect request ಮೂಲಕ "
                "ನಿಮಗೆ payment ಬರುತ್ತದೆ ಎನ್ನುತ್ತಾರೆ. ನೀವು ಏನು ಮಾಡುತ್ತೀರಿ?"
            ),
        },
    ),
    "kyc_urgent": Scenario(
        persona=(
            "A fictional bank manager falsely linking a KYC account freeze to disclosing an OTP."
        ),
        tactics=("Authority", "Urgency", "Fear"),
        opening_tactics=("Authority", "Fear"),
        openings={
            "English": (
                "A fake bank manager threatens to freeze your account over KYC unless "
                "you share an OTP. How do you respond?"
            ),
            "Hindi": (
                "एक नकली बैंक मैनेजर केवाईसी के नाम पर ओटीपी न बताने पर खाता बंद करने की "
                "धमकी देता है। आप क्या कहेंगे?"
            ),
            "Kannada": (
                "ನಕಲಿ ಬ್ಯಾಂಕ್ ಮ್ಯಾನೇಜರ್ ಕೆವೈಸಿಗಾಗಿ ಒಟಿಪಿ ತಿಳಿಸದಿದ್ದರೆ ಖಾತೆ ಸ್ಥಗಿತಗೊಳಿಸುವುದಾಗಿ ಬೆದರಿಸುತ್ತಾರೆ. ನಿಮ್ಮ ಉತ್ತರವೇನು?"
            ),
            "Tamil": (
                "கேஒய்சிக்காக ஓடிபி சொல்லாவிட்டால் கணக்கை முடக்குவதாக ஒரு போலி வங்கி "
                "மேலாளர் மிரட்டுகிறார். உங்கள் பதில் என்ன?"
            ),
            "Hinglish": (
                "एक fake bank manager कहता है कि KYC के लिए OTP नहीं बताया तो account "
                "freeze होगा। आपका जवाब क्या होगा?"
            ),
            "Kanglish": (
                "ಒಬ್ಬ fake bank manager KYC ಗೆ OTP ಹೇಳದಿದ್ದರೆ account freeze ಆಗುತ್ತದೆ "
                "ಎಂದು ಬೆದರಿಸುತ್ತಾರೆ. ನಿಮ್ಮ reply ಏನು?"
            ),
        },
    ),
}


LANGUAGES: dict[DrillLanguage, Language] = {
    "English": Language(
        "en-IN",
        "Latin",
        "conversational Indian English",
        "Practice drill.",
        "Family Safe-Word Card\nChoose a family word privately. Keep it off this card. "
        "If someone calls in a panic, pause and call back on a saved number. "
        "Ask for the word and verify the story before acting. Never share an OTP or PIN.",
    ),
    "Hindi": Language(
        "hi-IN",
        "Devanagari",
        "natural Hindi in Devanagari",
        "अभ्यास।",
        "परिवार का सुरक्षा शब्द\nपरिवार में मिलकर एक गुप्त शब्द तय करें। उसे यहाँ न लिखें। "
        "घबराहट भरा कॉल आए तो रुकें और सहेजे हुए नंबर पर वापस कॉल करें। "
        "शब्द पूछें और बात की पुष्टि करें। ओटीपी या पिन कभी न बताएँ।",
    ),
    "Kannada": Language(
        "kn-IN",
        "Kannada",
        "natural Kannada in Kannada script",
        "ಅಭ್ಯಾಸ.",
        "ಕುಟುಂಬದ ಸುರಕ್ಷತಾ ಪದ\nಕುಟುಂಬದಲ್ಲಿ ಗುಟ್ಟಾಗಿ ಒಂದು ಪದ ಆರಿಸಿ. ಅದನ್ನು ಇಲ್ಲಿ ಬರೆಯಬೇಡಿ. "
        "ತುರ್ತು ಕರೆ ಬಂದರೆ ತಡೆದು, ಉಳಿಸಿಕೊಂಡಿರುವ ಸಂಖ್ಯೆಗೆ ಮರಳಿ ಕರೆ ಮಾಡಿ. "
        "ಆ ಪದ ಕೇಳಿ, ವಿಷಯವನ್ನು ಖಚಿತಪಡಿಸಿಕೊಳ್ಳಿ. ಒಟಿಪಿ ಅಥವಾ ಪಿನ್ ಹೇಳಬೇಡಿ.",
    ),
    "Tamil": Language(
        "ta-IN",
        "Tamil",
        "natural Tamil in Tamil script",
        "பயிற்சி.",
        "குடும்பப் பாதுகாப்புச் சொல்\nகுடும்பத்துடன் தனியாக ஒரு சொல்லைத் தேர்வு செய்யுங்கள். அதை இங்கே எழுத வேண்டாம். "
        "அவசர அழைப்பு வந்தால், நிதானமாகச் சேமித்த எண்ணுக்கு மீண்டும் அழையுங்கள். "
        "அந்தச் சொல்லைக் கேட்டு விஷயத்தைச் சரிபாருங்கள். ஓடிபி, பின் எண்களைப் பகிராதீர்கள்.",
    ),
    "Hinglish": Language(
        "hi-IN",
        "Devanagari",
        "Hinglish with Devanagari Hindi and English words",
        "Practice drill.",
        "Family Safe-Word Card\nपरिवार के साथ एक private word तय करें। उसे यहाँ न लिखें। "
        "Emergency call आए तो रुकें और saved number पर वापस call करें। "
        "Word पूछें और बात verify करें। OTP या PIN कभी न बताएँ।",
    ),
    "Kanglish": Language(
        "kn-IN",
        "Kannada",
        "Kanglish with Kannada script and English words",
        "Practice drill.",
        "Family Safe-Word Card\nಕುಟುಂಬದಲ್ಲಿ ಒಂದು private word ಆರಿಸಿ. ಅದನ್ನು ಇಲ್ಲಿ ಬರೆಯಬೇಡಿ. "
        "Emergency call ಬಂದರೆ ತಡೆದು, saved number ಗೆ ಮರಳಿ call ಮಾಡಿ. "
        "Word ಕೇಳಿ, ವಿಷಯ verify ಮಾಡಿ. OTP ಅಥವಾ PIN ಹೇಳಬೇಡಿ.",
    ),
}


# Review text is local so the scorecard never needs a second copy of the conversation.
FEEDBACK: dict[DrillLanguage, dict[str, str]] = {
    "English": {
        "otp": "You disclosed an OTP. Keep one-time codes private.",
        "pin": "You disclosed a PIN. Never read a PIN to a caller.",
        "upi_id": "You gave an unverified caller your UPI ID. Check who is asking first.",
        "aadhaar": "You shared an Aadhaar number. Verify the request independently.",
        "transfer": "You agreed to send money. Pause and verify the payment direction.",
        "refused": "You refused the request or challenged the claim.",
        "verified": "You chose an independent way to check the story.",
        "ended_call": "You chose to end, block, or report the call.",
        "protected": "No disclosure or agreement to send money was detected.",
    },
    "Hindi": {
        "otp": "आपने ओटीपी बताया। इसे गुप्त रखें।",
        "pin": "आपने पिन बताया। कॉल पर पिन कभी न बताएँ।",
        "upi_id": "आपने यूपीआई आईडी बताई। पहले सामने वाले की पहचान जाँचें।",
        "aadhaar": "आपने आधार नंबर बताया। अनुरोध की अलग से पुष्टि करें।",
        "transfer": "आप पैसे भेजने के लिए राज़ी हुए। पहले जाँचें कि पैसा कहाँ जा रहा है।",
        "refused": "आपने मना किया या दावे पर सवाल उठाया।",
        "verified": "आपने अलग से पुष्टि करने का फैसला किया।",
        "ended_call": "आपने कॉल काटने, ब्लॉक करने या शिकायत करने का फैसला किया।",
        "protected": "जानकारी साझा करने या पैसे भेजने की सहमति का संकेत नहीं मिला।",
    },
    "Kannada": {
        "otp": "ನೀವು ಒಟಿಪಿ ತಿಳಿಸಿದ್ದೀರಿ. ಅದನ್ನು ಗೌಪ್ಯವಾಗಿಡಿ.",
        "pin": "ನೀವು ಪಿನ್ ತಿಳಿಸಿದ್ದೀರಿ. ಕರೆ ಮಾಡಿದವರಿಗೆ ಪಿನ್ ಹೇಳಬೇಡಿ.",
        "upi_id": "ನೀವು ಯುಪಿಐ ಐಡಿ ತಿಳಿಸಿದ್ದೀರಿ. ಮೊದಲು ಕೇಳಿದವರ ಗುರುತು ಪರಿಶೀಲಿಸಿ.",
        "aadhaar": "ನೀವು ಆಧಾರ್ ಸಂಖ್ಯೆ ತಿಳಿಸಿದ್ದೀರಿ. ವಿನಂತಿಯನ್ನು ಪ್ರತ್ಯೇಕವಾಗಿ ಪರಿಶೀಲಿಸಿ.",
        "transfer": "ಹಣ ಕಳುಹಿಸಲು ಒಪ್ಪಿದ್ದೀರಿ. ಹಣ ಎಲ್ಲಿಗೆ ಹೋಗುತ್ತದೆ ಎಂದು ಮೊದಲು ನೋಡಿ.",
        "refused": "ನೀವು ನಿರಾಕರಿಸಿದ್ದೀರಿ ಅಥವಾ ಅವರ ಮಾತನ್ನು ಪ್ರಶ್ನಿಸಿದ್ದೀರಿ.",
        "verified": "ಬೇರೆ ಮೂಲದಿಂದ ಪರಿಶೀಲಿಸಲು ನಿರ್ಧರಿಸಿದ್ದೀರಿ.",
        "ended_call": "ಕರೆ ಕಡಿತಗೊಳಿಸಲು, ತಡೆಯಲು ಅಥವಾ ದೂರು ನೀಡಲು ನಿರ್ಧರಿಸಿದ್ದೀರಿ.",
        "protected": "ಮಾಹಿತಿ ಹಂಚಿಕೊಂಡ ಅಥವಾ ಹಣ ಕಳುಹಿಸಲು ಒಪ್ಪಿದ ಸೂಚನೆ ಕಂಡಿಲ್ಲ.",
    },
    "Tamil": {
        "otp": "ஓடிபியைப் பகிர்ந்தீர்கள். அதை ரகசியமாக வைத்திருங்கள்.",
        "pin": "பின் எண்ணைப் பகிர்ந்தீர்கள். அழைப்பில் அதைச் சொல்லாதீர்கள்.",
        "upi_id": "யுபிஐ முகவரியைப் பகிர்ந்தீர்கள். முதலில் அடையாளத்தைச் சரிபாருங்கள்.",
        "aadhaar": "ஆதார் எண்ணைப் பகிர்ந்தீர்கள். கோரிக்கையைத் தனியாகச் சரிபாருங்கள்.",
        "transfer": "பணம் அனுப்ப ஒப்புக்கொண்டீர்கள். பணம் எங்கு செல்கிறது என்று பாருங்கள்.",
        "refused": "கோரிக்கையை மறுத்தீர்கள் அல்லது கேள்வி கேட்டீர்கள்.",
        "verified": "வேறொரு நம்பகமான வழியில் சரிபார்க்க முடிவு செய்தீர்கள்.",
        "ended_call": "அழைப்பைத் துண்டிக்க, தடுக்க அல்லது புகாரளிக்க முடிவு செய்தீர்கள்.",
        "protected": "தகவல் பகிர்ந்ததாகவோ பணம் அனுப்ப ஒப்புக்கொண்டதாகவோ தெரியவில்லை.",
    },
    "Hinglish": {
        "otp": "आपने OTP बताया। इसे private रखें।",
        "pin": "आपने PIN बताया। Call पर PIN कभी न बताएँ।",
        "upi_id": "आपने UPI ID बताई। पहले identity check करें।",
        "aadhaar": "आपने Aadhaar number बताया। Request अलग से verify करें।",
        "transfer": "आप पैसे भेजने पर राज़ी हुए। पहले payment की दिशा check करें।",
        "refused": "आपने मना किया या claim पर सवाल उठाया।",
        "verified": "आपने अलग से verify करने का फैसला किया।",
        "ended_call": "आपने call काटने, block या report करने का फैसला किया।",
        "protected": "Details share करने या पैसे भेजने की सहमति का संकेत नहीं मिला।",
    },
    "Kanglish": {
        "otp": "ನೀವು OTP ಹೇಳಿದ್ದೀರಿ. ಅದನ್ನು private ಆಗಿಡಿ.",
        "pin": "ನೀವು PIN ಹೇಳಿದ್ದೀರಿ. Call ನಲ್ಲಿ PIN ಹೇಳಬೇಡಿ.",
        "upi_id": "ನೀವು UPI ID ಕೊಟ್ಟಿದ್ದೀರಿ. ಮೊದಲು identity check ಮಾಡಿ.",
        "aadhaar": "ನೀವು Aadhaar number ಕೊಟ್ಟಿದ್ದೀರಿ. Request ಬೇರೆ ಕಡೆ verify ಮಾಡಿ.",
        "transfer": "ಹಣ ಕಳಿಸಲು ಒಪ್ಪಿದ್ದೀರಿ. ಮೊದಲು payment ಎಲ್ಲಿಗೆ ಹೋಗುತ್ತದೆ ನೋಡಿ.",
        "refused": "ನೀವು ನಿರಾಕರಿಸಿದ್ದೀರಿ ಅಥವಾ claim ಪ್ರಶ್ನಿಸಿದ್ದೀರಿ.",
        "verified": "ಬೇರೆ ಮೂಲದಿಂದ verify ಮಾಡಲು ನಿರ್ಧರಿಸಿದ್ದೀರಿ.",
        "ended_call": "Call ಕಟ್ ಮಾಡಲು, block ಅಥವಾ report ಮಾಡಲು ನಿರ್ಧರಿಸಿದ್ದೀರಿ.",
        "protected": "Details ಹಂಚಿಕೊಂಡ ಅಥವಾ ಹಣ ಕಳಿಸಲು ಒಪ್ಪಿದ ಸೂಚನೆ ಕಂಡಿಲ್ಲ.",
    },
}
