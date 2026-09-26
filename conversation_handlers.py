"""
Stateful conversation handler for Vera (magicpin AI Challenge).
Handles multi-turn replies, auto-reply detection, intent transitions,
hostility management, and off-topic redirection.
"""

from typing import Dict, Any, Tuple
import re

class ConversationHandler:
    def __init__(self):
        # Store state per conversation_id
        # conv_id -> {"history": [...], "merchant_id": str, "trigger_id": str, "auto_reply_count": int, "state": str}
        self.state: Dict[str, Dict[str, Any]] = {}

    def is_auto_reply(self, message: str) -> bool:
        """Detect standard WhatsApp Business automated responses."""
        msg_lower = message.lower().strip()
        auto_patterns = [
            r"thank you for contacting",
            r"our team will respond shortly",
            r"automated assistant",
            r"aapki jaankari ke liye.*shukriya",
            r"main aapki.*sujhaav.*pahuncha",
            r"auto.*reply",
            r"automatic response",
            r"we are currently unavailable",
            r"thanks for reaching out",
            r"we will get back to you",
            r"this is an automated message"
        ]
        for pattern in auto_patterns:
            if re.search(pattern, msg_lower):
                return True
        return False

    def is_hostile_or_optout(self, message: str) -> bool:
        """Detect opt-out or hostile merchant messages."""
        msg_lower = message.lower().strip()
        optout_patterns = [
            r"\bstop\b",
            r"not interested",
            r"don't message",
            r"dont message",
            r"remove me",
            r"useless spam",
            r"stop spamming",
            r"unsubscribe",
            r"never message",
            r"leave me alone",
            r"shut up",
            r"f\*\*k",
            r"bothering me"
        ]
        for pattern in optout_patterns:
            if re.search(pattern, msg_lower):
                return True
        return False

    def is_intent_commitment(self, message: str) -> bool:
        """Detect explicit acceptance / intent to proceed."""
        msg_lower = message.lower().strip()
        intent_patterns = [
            r"\byes\b",
            r"\bha\b",
            r"\bhaan\b",
            r"let's do it",
            r"lets do it",
            r"send.*abstract",
            r"send.*draft",
            r"go ahead",
            r"sure",
            r"ok",
            r"okay",
            r"proceed",
            r"whats next",
            r"what's next",
            r"do it",
            r"chalega",
            r"kar do",
            r"update.*profile"
        ]
        for pattern in intent_patterns:
            if re.search(pattern, msg_lower):
                return True
        return False

    def is_off_topic(self, message: str) -> bool:
        """Detect off-topic curveball queries."""
        msg_lower = message.lower().strip()
        off_topic_words = ["gst", "tax", "weather", "loan", "bank account", "electricity", "ipl score", "movie"]
        return any(w in msg_lower for w in off_topic_words)

    def handle_reply(self, conv_id: str, merchant_id: str | None, customer_id: str | None,
                     from_role: str, message: str, turn_number: int,
                     merchant_context: Dict[str, Any] = None) -> Dict[str, Any]:
        """
        Process incoming reply turn and return action object:
        {"action": "send" | "wait" | "end", "body": str, "cta": str, "rationale": str, "wait_seconds": int}
        """
        conv = self.state.setdefault(conv_id, {
            "history": [],
            "merchant_id": merchant_id,
            "customer_id": customer_id,
            "auto_reply_count": 0,
            "status": "active"
        })
        
        conv["history"].append({"turn": turn_number, "from": from_role, "msg": message})
        
        owner_name = "there"
        if merchant_context and "identity" in merchant_context:
            owner_name = merchant_context["identity"].get("owner_first_name") or merchant_context["identity"].get("name", "there")

        # 1. Hostile / Opt-out Check
        if self.is_hostile_or_optout(message):
            conv["status"] = "ended"
            return {
                "action": "end",
                "rationale": "Merchant requested to stop or showed hostility; gracefully ending conversation and opting out."
            }

        # 2. Auto-reply Check
        if self.is_auto_reply(message):
            conv["auto_reply_count"] += 1
            conv["status"] = "ended"
            return {
                "action": "wait",
                "wait_seconds": 14400,
                "rationale": "Detected merchant auto-reply ('Thank you for contacting' / automated message); backing off 4 hours to wait for owner."
            }

        # Reset auto-reply counter since this is a real human reply
        conv["auto_reply_count"] = 0

        # 3. Off-topic handling
        if self.is_off_topic(message):
            topic = "that request"
            if "gst" in message.lower(): topic = "GST filing"
            elif "tax" in message.lower(): topic = "tax matters"
            return {
                "action": "send",
                "body": f"I'll have to leave {topic} to your specialist — that's outside what I manage for your Google profile. Coming back to our setup — should we proceed with updating your profile?",
                "cta": "binary_yes_no",
                "rationale": f"Out-of-scope query ({topic}) politely declined; redirected back to core engagement objective."
            }

        # 4. Intent Commitment Transition (Pitch mode -> Action mode)
        if self.is_intent_commitment(message):
            conv["status"] = "action_mode"
            return {
                "action": "send",
                "body": f"Great! I've generated the update package for {owner_name}. Abstract/draft is ready: 'Special offer active on Google profile & 2-min patient update ready'. Reply CONFIRM to publish now.",
                "cta": "binary_confirm_cancel",
                "rationale": "Merchant expressed explicit commitment; switched immediately from pitch/qualification mode to action mode."
            }

        # 5. Default follow-up for general reply
        return {
            "action": "send",
            "body": f"Got it! I've noted that. I can schedule this update for tomorrow 10 AM to maximize your local reach in your area. Works for you?",
            "cta": "binary_yes_no",
            "rationale": "Acknowledged merchant input and proposed low-friction next step."
        }


def respond(state: Dict[str, Any], merchant_message: str) -> Dict[str, Any]:
    """Helper module function as specified in challenge brief §7.4."""
    handler = ConversationHandler()
    conv_id = state.get("conversation_id", "default_conv")
    return handler.handle_reply(
        conv_id=conv_id,
        merchant_id=state.get("merchant_id"),
        customer_id=state.get("customer_id"),
        from_role="merchant",
        message=merchant_message,
        turn_number=state.get("turn_number", 2),
        merchant_context=state.get("merchant_context")
    )
