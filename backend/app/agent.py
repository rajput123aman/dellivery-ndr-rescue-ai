"""Conversation policy. Customer text and address fields stay in the application."""
import json
import os
import re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import httpx

IST = ZoneInfo("Asia/Kolkata")
SLOTS = ("morning", "afternoon", "evening")

GREETINGS = {
    "en": "Your delivery was missed. Would you like to choose another time, update your address, or switch to prepaid?",
    "hi": "आपकी डिलीवरी नहीं हो पाई। क्या आप नया समय चुनना, पता बदलना या प्रीपेड करना चाहेंगे?",
    "hinglish": "Aapki delivery miss ho gayi. Naya slot, address update ya prepaid mein se kya chahiye?",
    "ta": "உங்கள் டெலிவரி நடைபெறவில்லை. புதிய நேரம், முகவரி மாற்றம் அல்லது முன்பணம் செலுத்துதல் வேண்டுமா?",
}

REASON_GREETINGS = {
    "CUSTOMER_NOT_REACHABLE": {
        "en": "We couldn't reach you for your delivery. What date and time would work for another attempt?",
        "hi": "डिलीवरी के समय आपसे संपर्क नहीं हो पाया। दोबारा डिलीवरी के लिए कौन सी तारीख और समय ठीक रहेगा?",
        "hinglish": "Delivery ke waqt aapse contact nahi ho paya. Dobara kis date aur slot mein delivery chahiye?",
        "ta": "டெலிவரியின் போது உங்களைத் தொடர்புகொள்ள முடியவில்லை. மீண்டும் எந்த நாள், நேரம் வசதியாக இருக்கும்?"},
    "ADDRESS_ISSUE": {
        "en": "The courier had trouble finding your address. Please share the corrected address and a nearby landmark.",
        "hi": "कूरियर को आपका पता ढूँढने में परेशानी हुई। कृपया सही पता और पास का लैंडमार्क बताएँ।",
        "hinglish": "Courier ko address nahi mila. Sahi address aur nearby landmark bata dijiye.",
        "ta": "கூரியருக்கு முகவரியைக் கண்டுபிடிக்க முடியவில்லை. சரியான முகவரி மற்றும் அருகிலுள்ள அடையாளத்தைத் தெரிவிக்கவும்."},
    "FUTURE_DELIVERY_REQUESTED": {
        "en": "You requested a later delivery. Which date and time slot would you prefer?",
        "hi": "आपने बाद में डिलीवरी का अनुरोध किया था। कौन सी तारीख और समय सुविधाजनक रहेगा?",
        "hinglish": "Aapne later delivery maangi thi. Kaunsi date aur slot theek rahega?",
        "ta": "நீங்கள் பின்னர் டெலிவரி கேட்டிருந்தீர்கள். எந்த நாள் மற்றும் நேரம் விருப்பம்?"},
    "CUSTOMER_REFUSED": {
        "en": "The delivery was declined. If you prefer, I can arrange another attempt or request a return. What would you like?",
        "hi": "डिलीवरी स्वीकार नहीं की गई थी। क्या आप दोबारा डिलीवरी चाहेंगे या वापसी?",
        "hinglish": "Delivery decline hui thi. Dobara attempt chahiye ya return karna hai?",
        "ta": "டெலிவரி மறுக்கப்பட்டது. மீண்டும் முயற்சி செய்யவா அல்லது திருப்பி அனுப்பவா?"},
    "COD_NOT_READY": {
        "en": "The cash payment wasn't ready at delivery. Would you like to switch to prepaid or choose another slot?",
        "hi": "डिलीवरी के समय नकद भुगतान तैयार नहीं था। क्या आप प्रीपेड करना या नया समय चुनना चाहेंगे?",
        "hinglish": "Delivery par cash ready nahi tha. Prepaid karna hai ya naya slot chahiye?",
        "ta": "டெலிவரியின் போது பணம் தயாராக இல்லை. முன்பணம் செலுத்தவா அல்லது புதிய நேரம் தேர்ந்தெடுக்கவா?"},
}


def greeting(reason, lang):
    return REASON_GREETINGS.get(reason, {}).get(lang, GREETINGS.get(lang, GREETINGS["en"]))


def confirmation(pending, lang):
    payload = pending["payload"]
    labels = {"en": "Please confirm", "hi": "कृपया पुष्टि करें", "hinglish": "Confirm karein", "ta": "உறுதிப்படுத்தவும்"}
    if pending["kind"] == "reattempt":
        detail = f'{payload["date"]}, {payload["slot"]}'
    elif pending["kind"] == "address":
        detail = ", ".join(payload[k] for k in ("line1", "landmark", "city", "pincode"))
    else:
        return ""
    return labels.get(lang, labels["en"]) + " · " + detail + "."

PHRASES = {
    "en": {"slot": "Please share a date and morning, afternoon or evening.", "address": "Please provide the house number, street, landmark, city and six-digit PIN using the address form.", "prepaid": "The courier system can send a payment link. Confirm switching to prepaid?", "rto": "Confirm that you want to return this shipment?", "confirm": "Please confirm this update with YES, or say no to change it.", "done": "Your update has been recorded.", "cancel": "Okay. What would you like to do instead?", "end": "Thank you. I will pass this to our operations team.", "invalid": "Please choose a date from today through the next 3 days, excluding Sunday, and a valid slot."},
    "hi": {"slot": "कृपया तारीख और सुबह, दोपहर या शाम चुनें।", "address": "कृपया घर का नंबर, सड़क, लैंडमार्क, शहर और छह अंकों का पिन दें।", "prepaid": "TMS भुगतान लिंक भेज सकता है। प्रीपेड करने की पुष्टि करें?", "rto": "क्या आप पार्सल वापस भेजने की पुष्टि करते हैं?", "confirm": "पुष्टि के लिए YES या बदलने के लिए NO लिखें।", "done": "आपका अपडेट दर्ज हो गया है।", "cancel": "ठीक है। आप क्या करना चाहेंगे?", "end": "धन्यवाद। हमारी टीम आगे मदद करेगी।", "invalid": "आज से अगले तीन दिनों में रविवार छोड़कर तारीख और समय चुनें।"},
    "hinglish": {"slot": "Date aur morning, afternoon ya evening slot bata dijiye.", "address": "Address form mein house number, street, landmark, city aur 6 digit PIN dein.", "prepaid": "TMS payment link bhej sakta hai. Prepaid confirm karein?", "rto": "Kya aap shipment return karna confirm karte hain?", "confirm": "Confirm karne ke liye YES ya badalne ke liye NO likhein.", "done": "Aapka update record ho gaya hai.", "cancel": "Theek hai. Aap kya karna chahenge?", "end": "Shukriya. Hamari team aage madad karegi.", "invalid": "Aaj se 3 din ke andar Sunday chhodkar date aur slot chunein."},
    "ta": {"slot": "தேதியையும் காலை, மதியம் அல்லது மாலை நேரத்தையும் தெரிவிக்கவும்.", "address": "வீட்டு எண், தெரு, அடையாளம், நகரம் மற்றும் ஆறு இலக்க PIN வழங்கவும்.", "prepaid": "கட்டண இணைப்பை அனுப்பலாம். முன்பணத்தை உறுதிப்படுத்துகிறீர்களா?", "rto": "பார்சலைத் திருப்பி அனுப்ப உறுதிப்படுத்துகிறீர்களா?", "confirm": "உறுதிப்படுத்த YES அல்லது மாற்ற NO என எழுதவும்.", "done": "உங்கள் மாற்றம் பதிவு செய்யப்பட்டது.", "cancel": "சரி. வேறு என்ன செய்யலாம்?", "end": "நன்றி. எங்கள் குழு உதவும்.", "invalid": "ஞாயிறு தவிர அடுத்த மூன்று நாட்களுக்குள் தேதி மற்றும் நேரத்தைத் தேர்ந்தெடுக்கவும்."},
}


def language(text, previous="en"):
    if re.search(r"[\u0b80-\u0bff]", text):
        return "ta"
    if re.search(r"[\u0900-\u097f]", text):
        return "hi"
    if re.search(r"\b(hai|nahi|kal|mujhe|mera|meri|haan|subah|shaam|pata|karna|chahiye|baje|theek|abhi|dobara)\b", text, re.I):
        return "hinglish"
    return previous if text.strip().lower() in {"yes", "no", "ok", "haan", "हाँ", "ஆம்", "stop"} else "en"


def is_stop(text):
    return bool(re.search(r"\b(stop|unsubscribe)\b|बंद करो|मैसेज मत|செய்தி அனுப்ப வேண்டாம்", text, re.I))


def boundary(text):
    if re.search(r"\b(refund|discount|free delivery|free shipping)\b|रिफंड|छूट|मुफ्त|தள்ளுபடி|இலவச", text, re.I):
        return "no_promise"
    if re.search(r"\b(other order|another order|wrong order|different order|weather|cricket)\b|दूसरा ऑर्डर|मौसम|வேறு ஆர்டர்|வானிலை", text, re.I):
        return "redirect"
    if re.search(r"\b(idiot|stupid|fuck|shit|bakwas|bewakoof|pagal)\b|बेवकूफ|बकवास|मूर्ख|முட்டாள்|போடா|பைத்தியம்", text, re.I):
        return "end"
    return None


def yes(text):
    t = text.strip().lower().strip(".! ,")
    return t in {"yes", "confirm", "haan", "हाँ", "हां", "ஆம்", "சரி", "ok", "okay"} or bool(
        re.fullmatch(r"(?:yes|yeah|haan|हाँ|हां|ஆம்|ok|okay)[, ]+(?:correct|please|confirm|sure|do it|sahi hai|ठीक है|सही है|सही|சரி)", t))


def no(text):
    return text.strip().lower().strip(".! ") in {"no", "cancel", "nahi", "नहीं", "இல்லை"}


def intent(text):
    t = text.lower()
    patterns = [
        ("rto", r"\b(rto|return|never ordered|did not order|didn't order|didnt order|don't want|dont want|refuse|cancel|order.*nahi kiya|order nahi)\b|वापस|ऑर्डर नहीं|मंगाया नहीं|ஆர்டர் செய்யவில்லை|திருப்பி அனுப்ப|வேண்டாம்|return pann"),
        ("prepaid", r"\b(prepaid|online|upi|pay online|cash nahi|payment link)\b|प्रीपेड|ऑनलाइन|ப்ரீபெய்ட்|ஆன்லைன்|பணம் இல்லை|முன்பணம்"),
        ("address", r"\b(address|pata|location|landmark|pin code|pincode)\b|पता|पिन|முகவரி"),
        ("slot", r"\b(slot|tomorrow|today|monday|tuesday|wednesday|thursday|friday|saturday|kal|parso|subah|shaam|reschedule|deliver|morning|afternoon|evening)\b|आज|कल|परसों|सुबह|शाम|दोपहर|நாளை|இன்று|காலை|மாலை|மதியம்"),
    ]
    return next((kind for kind, pattern in patterns if re.search(pattern, t)), None)


def classify(text):
    direct = intent(text)
    if direct:
        return direct
    key = os.getenv("GEMINI_API_KEY")
    # Only a closed vocabulary can enter the model request.
    vocabulary = set("receive received deliver delivery later tomorrow today time busy unavailable cash pay online payment order ordered return cancel address location change morning afternoon evening please nahi kal pata subah shaam chahiye".split())
    words = [w for w in re.findall(r"[a-z]+", text.lower()) if w in vocabulary]
    if not key or not words:
        return None
    model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
    prompt = ("Classify these customer service keywords into exactly one of "
              "slot, address, prepaid, rto, unknown. Return only that label. Keywords: " + " ".join(words))
    try:
        response = httpx.post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                              headers={"x-goog-api-key": key},
                              json={"contents": [{"parts": [{"text": prompt}]}], "generationConfig": {"temperature": 0}},
                              timeout=12)
        response.raise_for_status()
        label = response.json()["candidates"][0]["content"]["parts"][0]["text"].strip().lower()
        return label if label in {"slot", "address", "prepaid", "rto"} else None
    except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError):
        return None


def valid_slot(date, slot, today=None):
    today = today or datetime.now(IST).date()
    try:
        day = datetime.strptime(date, "%Y-%m-%d").date()
        return today <= day <= today + timedelta(days=3) and day.weekday() != 6 and slot in SLOTS
    except (ValueError, TypeError):
        return False


def extract_slot(text):
    today = datetime.now(IST).date()
    match = re.search(r"\b\d{4}-\d{2}-\d{2}\b", text)
    date = match.group() if match else None
    if not date and re.search(r"day after tomorrow|\bparso\b|परसों|நாளை மறுநாள்", text, re.I):
        date = (today + timedelta(days=2)).isoformat()
    elif not date and re.search(r"\b(tomorrow|kal)\b|कल|நாளை", text, re.I):
        date = (today + timedelta(days=1)).isoformat()
    elif not date and re.search(r"\btoday\b|आज|இன்று", text, re.I):
        date = today.isoformat()
    if not date:
        for index, name in enumerate(("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")):
            if re.search(r"\b" + name + r"\b", text, re.I):
                date = (today + timedelta(days=(index - today.weekday()) % 7)).isoformat()
                break
    slot = None
    for name, pattern in [("morning", r"morning|subah|सुबह|காலை"), ("afternoon", r"afternoon|dopahar|दोपहर|மதியம்"), ("evening", r"evening|shaam|शाम|மாலை")]:
        if re.search(pattern, text, re.I):
            slot = name
            break
    return date, slot


def extract_address(text, city=""):
    """Recognize common chat address formats. Ask for a form when incomplete."""
    pin = re.search(r"\b[1-9]\d{5}\b", text)
    landmark = re.search(r"(?:near|landmark|लैंडमार्क|पास|அருகில்)\s*[:,-]?\s*(.+?)(?=,?\s*(?:pin(?:code| code)?|पिन|பின்)\b|$)", text, re.I)
    if landmark and (re.search(r"के\s+पास|ke\s+paas|அருகில்\s*[,.)]?\s*(?:பின்|pin|$)", text, re.I)):
        landmark = None
    if not pin or not city:
        return None
    if not landmark:
        prefix = text[:pin.start()].strip()
        prefix = re.sub(r"(?:pin(?:code| code)?|पिन|பின்)\s*[:,-]?\s*$", "", prefix, flags=re.I).strip(" ,")
        prefix = re.sub(r",\s*" + re.escape(city) + r"(?:\s+[^,]*)?$", "", prefix, flags=re.I).strip(" ,")
        prefix = re.split(r"[.!?]\s+", prefix)[-1]
        prefix = re.sub(r"^.*?(?:address\s*(?:is|:|=)|पता है|पता:|पता|முகவரி:|முகவரி)\s*", "", prefix, flags=re.I)
        if "," not in prefix:
            return None
        line, mark = (part.strip(" ,.") for part in prefix.rsplit(",", 1))
        line = clean_address_prefix(line)
        mark = clean_landmark(mark)
        if not line or not mark or len(line) > 300 or len(mark) > 200:
            return None
        return {"line1": line, "landmark": mark, "city": city, "pincode": pin.group()}
    before = text[:landmark.start()].strip(" ,.")
    before = re.split(r"[.!?]\s+", before)[-1]
    before = re.sub(r"^.*?(?:address\s*(?:is|:|=)|पता है|पता:|पता|முகவரி:|முகவரி)\s*", "", before, flags=re.I)
    before = clean_address_prefix(before)
    if not before or len(before) > 300:
        return None
    mark = clean_landmark(landmark.group(1))
    if not mark or len(mark) > 200:
        return None
    return {"line1": before, "landmark": mark, "city": city, "pincode": pin.group()}


def clean_address_prefix(value):
    value = re.sub(r"^.{0,45}?\b(?:is|hai)\s+", "", value, flags=re.I)
    value = re.sub(r"^(?:है|हैं|नोट कर लो|नोट करें)\s+", "", value)
    return value.strip(" ,:.")


def clean_landmark(value):
    value = value.split(",", 1)[0]
    value = re.sub(r"^(?:is|hai)\s+", "", value.strip(" ,:."), flags=re.I)
    value = re.split(r"\s+(?:ke paas|ke pass|के पास|அருகில்)", value, maxsplit=1, flags=re.I)[0]
    value = re.sub(r"\s+(?:pin(?:code| code)?|पिन|பின்)\s*$", "", value, flags=re.I)
    return value.strip(" ,:.")


def reply(lang, phrase, tone="professional and concise"):
    extra = {
        "en": {"no_promise": "I cannot promise a refund or discount. Would you prefer another delivery time or a return?", "redirect": "I can help with this shipment. For another order, please contact the operations desk."},
        "hi": {"no_promise": "मैं रिफंड या छूट का वादा नहीं कर सकता। नया समय चुनेंगे या पार्सल वापस करेंगे?", "redirect": "मैं इस शिपमेंट में मदद कर सकता हूँ। दूसरे ऑर्डर के लिए हमारी टीम से संपर्क करें।"},
        "hinglish": {"no_promise": "Refund ya discount ka promise nahi kar sakta. Naya slot ya return chahiye?", "redirect": "Main is shipment mein help kar sakta hoon. Doosre order ke liye desk se contact karein."},
        "ta": {"no_promise": "பணம் திரும்புதல் அல்லது தள்ளுபடியை உறுதிப்படுத்த முடியாது. புதிய நேரமா அல்லது திருப்பி அனுப்ப வேண்டுமா?", "redirect": "இந்த பார்சலுக்கு உதவ முடியும். வேறு ஆர்டருக்கு எங்கள் குழுவைத் தொடர்புகொள்ளவும்."},
    }
    extra["en"]["clarify"] = "Could you share a new slot, corrected address, prepaid preference or return request?"
    extra["hi"]["clarify"] = "क्या आप नया समय, सही पता, प्रीपेड या वापसी का विकल्प बता सकते हैं?"
    extra["hinglish"]["clarify"] = "Naya slot, sahi address, prepaid ya return mein se kya chahiye?"
    extra["ta"]["clarify"] = "புதிய நேரம், சரியான முகவரி, முன்பணம் அல்லது திருப்பி அனுப்புதல் பற்றி தெரிவிக்கவும்."
    extra["en"]["welcome"] = "How can I help with your delivery?"
    extra["hi"]["welcome"] = "आपकी डिलीवरी में मैं कैसे मदद कर सकता हूँ?"
    extra["hinglish"]["welcome"] = "Aapki delivery mein kaise madad kar sakta hoon?"
    extra["ta"]["welcome"] = "உங்கள் டெலிவரிக்கு எப்படி உதவலாம்?"
    extra["en"]["close"] = "I understand. I will close this chat now. Thank you."
    extra["hi"]["close"] = "समझ गया। मैं यह बातचीत यहीं समाप्त करता हूँ। धन्यवाद।"
    extra["hinglish"]["close"] = "Samajh gaya. Main yeh chat ab band kar raha hoon. Shukriya."
    extra["ta"]["close"] = "புரிகிறது. இந்த உரையாடலை இப்போது முடிக்கிறேன். நன்றி."
    fallback = extra[lang][phrase] if phrase in extra[lang] else PHRASES[lang][phrase]
    key = os.getenv("GEMINI_API_KEY")
    if not key:
        return fallback
    # Only predefined phrases and language codes leave the app. No customer text,
    # identifiers, address, phone, or action payload is included.
    model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
    prompt = f"Rewrite this customer service message naturally in {lang}, using a {tone} tone. Preserve all meaning. Do not promise discounts, refunds or free delivery. Return only the message. Message: {fallback}"
    try:
        r = httpx.post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                       headers={"x-goog-api-key": key},
                       json={"contents": [{"parts": [{"text": prompt}]}], "generationConfig": {"temperature": 0.2}},
                       timeout=12)
        r.raise_for_status()
        result = r.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
        if re.search(r"refund|discount|free delivery|free shipping|रिफंड|छूट|मुफ्त|தள்ளுபடி|இலவச", result, re.I):
            return fallback
        return result[:700] if result else fallback
    except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError):
        return fallback
