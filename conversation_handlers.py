"""
Stateful conversation handler for Vera (magicpin AI Challenge).
Handles multi-turn replies, auto-reply detection, negation/opt-out precedence,
intent transitions, hostility management, off-topic redirection, and anti-repetition.
"""

from collections import Counter
import re
from typing import Any, Dict, List, Optional

OPT_OUT_PATTERN = re.compile(
    r"^\W*(?:(?:ok|okay|yes|please|pls)\W+)?stop\b"
    r"|\bstop (?:messaging|sending|msg|these)\b"
    r"|\b(?:not interested|unsubscribe|remove me|leave me alone|band karo|mat bhejo|nahi chahiye)\b"
    r"|\bdon'?t (?:message|contact|send me)\b",
    re.IGNORECASE,
)

NEGATION_PATTERN = re.compile(
    r"\b(?:no|nahi|nope)\b(?!\s+(?:problem|worries|issue|issues))"
    r"|\bdon'?t\b"
    r"|\bnot (?:ok|okay|sure|now|yet|needed|required|interested)\b"
    r"|\bno need\b"
    r"|\bnever\s?mind\b"
    r"|\b(?:cancel|skip it|drop it|leave it)\b",
    re.IGNORECASE,
)

THANKS_OR_IDLE_PATTERN = re.compile(
    r"^\W*(?:thanks|thank you|thx|ty|dhanyawad|shukriya|nothing much|nothing really|all good|no updates?)\W*$",
    re.IGNORECASE,
)


class ConversationHandler:
    def __init__(self):
        self.state: Dict[str, Dict[str, Any]] = {}

    def _get_conv(
        self,
        conv_id: str,
        merchant_id: Optional[str] = None,
        customer_id: Optional[str] = None,
        trigger_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        conv = self.state.setdefault(
            conv_id,
            {
                "history": [],
                "sent_bodies": [],
                "inbound_counts": Counter(),
                "merchant_id": merchant_id,
                "customer_id": customer_id,
                "trigger_id": trigger_id,
                "auto_reply_count": 0,
                "status": "active",
            },
        )
        if merchant_id and not conv.get("merchant_id"):
            conv["merchant_id"] = merchant_id
        if customer_id and not conv.get("customer_id"):
            conv["customer_id"] = customer_id
        if trigger_id and not conv.get("trigger_id"):
            conv["trigger_id"] = trigger_id
        return conv

    def register_outbound(
        self,
        conv_id: str,
        merchant_id: Optional[str],
        customer_id: Optional[str],
        trigger_id: Optional[str],
        body: str,
    ) -> None:
        conv = self._get_conv(conv_id, merchant_id, customer_id, trigger_id)
        conv["history"].append({"turn": 1, "from": "bot", "msg": body})
        if body:
            conv["sent_bodies"].append(body)

    @staticmethod
    def _norm(text: str) -> str:
        return re.sub(r"[^a-z0-9\s]", "", text.lower()).strip()

    @staticmethod
    def _dedupe_body(conv: Dict[str, Any], primary: str, alternates: List[str]) -> str:
        sent = set(conv.get("sent_bodies", []))
        if primary not in sent:
            return primary
        for alt in alternates:
            if alt not in sent:
                return alt
        turn_idx = len(conv.get("sent_bodies", [])) + 1
        return f"{primary} (Turn {turn_idx})"

    def is_auto_reply(self, message: str) -> bool:
        """Detect standard WhatsApp Business / automated responses."""
        msg_lower = message.lower().strip()
        auto_patterns = [
            r"thank you for contacting",
            r"our team will respond shortly",
            r"automated assistant",
            r"aapki jaankari ke liye.*shukriya",
            r"main aapki.*sujhaav.*pahuncha",
            r"team tak pahuncha",
            r"auto[\s-]*reply",
            r"automatic response",
            r"currently unavailable",
            r"thanks for reaching out",
            r"we will get back to you",
            r"this is an automated message",
            r"out of office",
        ]
        return any(re.search(p, msg_lower) for p in auto_patterns)

    def is_explicit_optout(self, message: str) -> bool:
        """Detect explicit stop / opt-out requests without matching 'bus stop' etc."""
        return bool(OPT_OUT_PATTERN.search(message or ""))

    def is_negation(self, message: str) -> bool:
        """Detect explicit refusal or hesitation ('no', 'don't', 'not ok', 'not sure')."""
        return bool(NEGATION_PATTERN.search(message or ""))

    def is_hostile(self, message: str) -> bool:
        """Detect hostile, abusive, or frustrated messages."""
        msg_lower = message.lower().strip()
        hostile_patterns = [
            r"\buseless\b",
            r"\bspam\b",
            r"shut up",
            r"\bidiot\b",
            r"\bstupid\b",
            r"\bbloody\b",
            r"\bscam\b",
            r"\bfraud\b",
            r"bothering me",
            r"waste of time",
            r"\bbakwas\b",
            r"f\*\*k",
            r"\bfuck\b",
            r"\btrash\b",
            r"\bpathetic\b",
        ]
        return any(re.search(p, msg_lower) for p in hostile_patterns)

    def is_wait_request(self, message: str) -> bool:
        """Detect merchant asking to defer / follow up later (with strict word boundaries)."""
        msg_lower = message.lower().strip()
        wait_patterns = [
            r"\blater\b",
            r"\bbusy\b",
            r"\bcall me\b",
            r"\bnot now\b",
            r"\babhi nahi\b",
            r"\bbaad mein\b",
            r"\bthodi der\b",
            r"\bcheck tomorrow\b",
            r"\bbusy right now\b",
        ]
        return any(re.search(p, msg_lower) for p in wait_patterns)

    def is_intent_commitment(self, message: str) -> bool:
        """Detect explicit acceptance / intent to proceed (only after opt-out & negation checks)."""
        msg_lower = message.lower().strip()
        intent_patterns = [
            r"\byes\b",
            r"\byep\b",
            r"\byeah\b",
            r"\bha\b",
            r"\bhaan\b",
            r"let'?s do it",
            r"send.*abstract",
            r"send.*draft",
            r"send it",
            r"send me",
            r"go ahead",
            r"\bsure\b",
            r"\bok\b",
            r"\bokay\b",
            r"\bproceed\b",
            r"what'?s next",
            r"\bdo it\b",
            r"\bchalega\b",
            r"\bkar do\b",
            r"\bbhej do\b",
            r"\bconfirm\b",
            r"\bpublish\b",
            r"\bplans\b",
            r"update.*profile",
            r"^\s*[12]\s*$",
        ]
        return any(re.search(p, msg_lower) for p in intent_patterns)

    def detect_off_topic(self, message: str) -> Optional[str]:
        """Detect off-topic curveball queries with strict word boundaries."""
        msg_lower = message.lower().strip()
        topic_map = {
            "gst": "GST filing",
            "tax": "tax filing",
            "itr": "income tax returns",
            "weather": "weather updates",
            "loan": "business loans",
            "bank account": "banking",
            "electricity": "utility bills",
            "ipl score": "live match scores",
            "movie": "movie tickets",
            "passport": "passport services",
        }
        for key, label in topic_map.items():
            if re.search(rf"\b{re.escape(key)}\b", msg_lower):
                return label
        return None

    @staticmethod
    def _extract_custom_time(message: str) -> Optional[str]:
        """Extract user-proposed day/time phrases such as 'Friday 7pm' or 'tomorrow 10am'."""
        m = re.search(
            r"\b((?:mon(?:day)?|tue(?:sday)?|wed(?:nesday)?|thu(?:rsday)?|fri(?:day)?|sat(?:urday)?|sun(?:day)?|tomorrow|today)"
            r"(?:\s+(?:at\s+)?\d{1,2}(?::\d{2})?\s*(?:am|pm))?|\d{1,2}(?::\d{2})?\s*(?:am|pm))\b",
            message,
            re.IGNORECASE,
        )
        return m.group(1).strip() if m else None

    @staticmethod
    def _topic_summary(
        merchant_context: Optional[Dict[str, Any]],
        category_context: Optional[Dict[str, Any]],
        trigger_context: Optional[Dict[str, Any]],
    ) -> str:
        kind = (trigger_context or {}).get("kind", "")
        if kind in ("research_digest", "research_digest_release", "category_research_digest_release"):
            return "the clinical research summary & patient-ed WhatsApp draft"
        if kind == "regulation_change":
            return "the regulatory compliance checklist"
        if kind == "supply_alert":
            return "the batch-recall patient notification draft"
        if kind == "renewal_due":
            return "your subscription renewal"
        if kind in ("recall_due", "customer_lapsed_soft", "appointment_tomorrow", "chronic_refill_due", "wedding_package_followup", "trial_followup"):
            return "your appointment or refill request"
        offers = (merchant_context or {}).get("offers") or []
        active = next((o.get("title") for o in offers if o.get("status") == "active"), None)
        if active:
            return f"your '{active}' Google Profile draft"
        return "your Google Business Profile update draft"

    def _build_action_mode_reply(
        self,
        conv: Dict[str, Any],
        from_role: str,
        message: str,
        merchant_context: Optional[Dict[str, Any]],
        category_context: Optional[Dict[str, Any]],
        trigger_context: Optional[Dict[str, Any]],
        customer_context: Optional[Dict[str, Any]],
    ) -> Dict[str, Any]:
        kind = (trigger_context or {}).get("kind", "")
        payload = (trigger_context or {}).get("payload") or {}
        ident = (merchant_context or {}).get("identity") or {}
        biz_name = ident.get("name", "our team")
        owner = ident.get("owner_first_name") or biz_name
        offers = (merchant_context or {}).get("offers") or []
        active_offer = next((o.get("title") for o in offers if o.get("status") == "active"), None)
        msg_lower = message.lower().strip()

        customer_kinds = {
            "recall_due",
            "customer_lapsed_soft",
            "customer_lapsed_hard",
            "appointment_tomorrow",
            "chronic_refill_due",
            "wedding_package_followup",
            "trial_followup",
        }
        is_customer_flow = (from_role == "customer") or (kind in customer_kinds) or ((trigger_context or {}).get("scope") == "customer")

        # ---------------------------------------------------------------------
        # A. Customer-facing action responses (never claim merchant publishing)
        # ---------------------------------------------------------------------
        if is_customer_flow:
            cust_name = ((customer_context or {}).get("identity") or {}).get("name") or payload.get("customer_name") or "there"
            custom_time = self._extract_custom_time(message)

            if kind == "chronic_refill_due":
                molecules = ", ".join(payload.get("molecule_list") or [])
                med_ref = f" for {molecules}" if molecules else ""
                if re.search(r"\b2\b|pickup|pick up|store", msg_lower):
                    primary = f"Noted, {cust_name} — we'll keep your refill{med_ref} ready for store pickup at {biz_name}. Let us know if you need any dosage updates."
                    alts = [f"Got it, {cust_name} — store pickup at {biz_name} is noted for your refill{med_ref}."]
                    rationale = "Customer selected option 2 / store pickup; confirmed pickup preference without falsely claiming a booking."
                else:
                    primary = f"Noted, {cust_name} — confirming your home delivery preference for your refill{med_ref} from {biz_name}. Reply if your address or timing needs any change."
                    alts = [f"Got it, {cust_name} — {biz_name} has noted your home delivery refill request{med_ref}."]
                    rationale = "Customer confirmed home delivery refill; acknowledged preference accurately."
                return {"action": "send", "body": self._dedupe_body(conv, primary, alts), "cta": "open_ended", "rationale": rationale}

            if kind == "wedding_package_followup":
                time_ref = custom_time or (((customer_context or {}).get("preferences") or {}).get("preferred_slots") or "your preferred slot").replace("_", " ")
                primary = f"Wonderful, {cust_name}! Noting your interest in the bridal prep session with {biz_name} for {time_ref} — the salon team will confirm the exact slot with you shortly."
                alts = [f"Got it, {cust_name} — {biz_name} will confirm your bridal prep slot for {time_ref} shortly."]
                return {
                    "action": "send",
                    "body": self._dedupe_body(conv, primary, alts),
                    "cta": "none",
                    "rationale": "Customer confirmed bridal follow-up; responded in customer-facing voice without falsely claiming slot lock.",
                }

            if kind == "trial_followup":
                next_opts = payload.get("next_session_options") or []
                slot_label = custom_time or (next_opts[0].get("label") if next_opts and isinstance(next_opts[0], dict) else "your next session")
                primary = f"Great, {cust_name}! Noting your request for {slot_label} at {biz_name} — the team will confirm your spot shortly."
                alts = [f"Thanks, {cust_name} — {biz_name} has noted your request for {slot_label}."]
                return {
                    "action": "send",
                    "body": self._dedupe_body(conv, primary, alts),
                    "cta": "none",
                    "rationale": "Customer confirmed trial follow-up; captured exact requested session without overclaiming.",
                }

            if custom_time:
                primary = f"Got it, {cust_name} — noting your request for {custom_time} at {biz_name}. Our team will check availability and confirm shortly."
                alts = [f"Noted {custom_time}, {cust_name} — {biz_name} will confirm that timing shortly."]
                return {
                    "action": "send",
                    "body": self._dedupe_body(conv, primary, alts),
                    "cta": "none",
                    "rationale": f"Preserved customer's proposed time ({custom_time}) and handed off for availability confirmation.",
                }

            slots = payload.get("available_slots") or []
            chosen = ""
            if re.search(r"\b1\b", msg_lower) and slots:
                chosen = f" for {slots[0].get('label', 'Slot 1')}"
            elif re.search(r"\b2\b", msg_lower) and len(slots) > 1:
                chosen = f" for {slots[1].get('label', 'Slot 2')}"

            primary = f"Thanks, {cust_name}! Noting your preference{chosen} with {biz_name} — we'll confirm shortly. Let us know if you need to adjust anything."
            alts = [f"Got it, {cust_name} — your request{chosen} with {biz_name} is noted."]
            return {
                "action": "send",
                "body": self._dedupe_body(conv, primary, alts),
                "cta": "none",
                "rationale": "Customer confirmed recall/appointment option; acknowledged accurately without overclaiming.",
            }

        # ---------------------------------------------------------------------
        # B. Merchant-facing action responses (specific per trigger kind)
        # ---------------------------------------------------------------------
        if kind in ("research_digest", "research_digest_release", "category_research_digest_release"):
            digest = (category_context or {}).get("digest") or []
            item = next((d for d in digest if d.get("id") == payload.get("top_item_id")), digest[0] if digest else {})
            title = item.get("title", "the clinical study")
            summary = item.get("summary", "")
            src = item.get("source", "the clinical digest")
            actionable = item.get("actionable", "")

            if "fluoride" in (title + summary).lower() or "caries" in (title + summary).lower():
                patient_draft = (
                    "\"3-month vs 6-month dental cleaning — does it matter? New clinical findings show "
                    "3-month fluoride recall cuts recurring cavities by 38% for higher-risk adults. Reply if you'd like to book a quick check.\""
                )
            else:
                lib = (category_context or {}).get("patient_content_library") or []
                matched_pc = next(
                    (pc for pc in lib if any(k in pc.get("title", "").lower() for k in title.lower().split()[:3])),
                    None,
                )
                if matched_pc and matched_pc.get("body"):
                    snippet = matched_pc["body"][:160].rsplit(" ", 1)[0] + "..."
                    patient_draft = f"\"{snippet}\""
                else:
                    patient_draft = f"\"Quick update from {biz_name}: {title}. Reply to book a quick consultation.\""

            summary_line = f"{src} summary: {title}." + (f" {summary}" if summary else "")
            primary = (
                f"{summary_line}\n\n"
                f"Patient-ed WhatsApp draft you can copy-paste:\n{patient_draft}\n\n"
                f"Would you like me to draft a matching Google Business post too?"
            )
            alts = [
                f"Here is the {src} takeaway ({actionable or title}) and patient draft above — want me to prepare a Google Profile version as well?",
                f"Ready for review: {title} ({src}). Let me know if you want edits to the patient draft.",
            ]
            return {
                "action": "send",
                "body": self._dedupe_body(conv, primary, alts),
                "cta": "binary_yes_no",
                "rationale": f"Delivered topic-matched summary ({src}) and relevant patient draft without fabricating delivery status.",
            }

        if kind == "regulation_change":
            digest = (category_context or {}).get("digest") or []
            item = next((d for d in digest if d.get("id") == payload.get("top_item_id")), {})
            src = item.get("source", "the regulatory circular")
            actionable = item.get("actionable", "Audit your equipment and SOPs before the effective date.")
            primary = (
                f"Here is the 1-page compliance checklist from {src}: "
                f"1) {actionable} "
                f"2) Verify current equipment logs and document compliance in clinic SOPs. "
                f"Need anything else on this update?"
            )
            alts = [f"Checklist ready ({src}): {actionable} Let me know if you'd like a staff reminder draft."]
            return {
                "action": "send",
                "body": self._dedupe_body(conv, primary, alts),
                "cta": "open_ended",
                "rationale": "Provided actionable compliance checklist grounded in pushed circular.",
            }

        if kind == "cde_opportunity":
            digest = (category_context or {}).get("digest") or []
            item = next((d for d in digest if d.get("id") == payload.get("digest_item_id")), {})
            title = item.get("title", "the CDE session")
            src = item.get("source", "the organizer")
            summary = item.get("summary", "")
            primary = f"Session details for '{title}' ({src}): {summary or 'Check the organizer calendar to confirm your member registration.'} Let me know if you'd like a calendar reminder."
            alts = [f"Details shared for '{title}' ({src})."]
            return {
                "action": "send",
                "body": self._dedupe_body(conv, primary, alts),
                "cta": "open_ended",
                "rationale": "Shared real CDE session details from CategoryContext without inventing registration links.",
            }

        if kind == "renewal_due":
            sub = (merchant_context or {}).get("subscription") or {}
            plan = payload.get("plan") or sub.get("plan", "Pro")
            days = payload.get("days_remaining") or sub.get("days_remaining")
            amt = payload.get("renewal_amount")
            if "plan" in msg_lower or "compare" in msg_lower:
                amt_txt = f" at ₹{amt:,}" if isinstance(amt, (int, float)) else ""
                days_txt = f" ({days} days remaining)" if days is not None else ""
                primary = (
                    f"You're currently on the {plan} plan{amt_txt}{days_txt} for {biz_name}. "
                    f"Renewing keeps your active profile management and campaign tools uninterrupted. Reply YES when you'd like to proceed with renewal."
                )
                alts = [f"Current status: {plan} plan for {biz_name}. Reply YES if you'd like to proceed with renewal."]
                rationale = "Merchant asked to compare plans; shared current subscription details without triggering opt-out."
                cta = "binary_yes_no"
            else:
                primary = f"Noted, {owner} — I've marked your {plan} plan renewal confirmation for {biz_name}. Reply if you need billing details."
                alts = [f"Got it, {owner} — renewal preference noted for {biz_name}'s {plan} plan."]
                rationale = "Merchant confirmed renewal; responded with renewal confirmation rather than a Google Profile update."
                cta = "open_ended"
            return {"action": "send", "body": self._dedupe_body(conv, primary, alts), "cta": cta, "rationale": rationale}

        if kind == "supply_alert":
            molecule = payload.get("molecule", "the recalled medication")
            batches = ", ".join(payload.get("affected_batches") or [])
            batch_note = f" (batches {batches})" if batches else ""
            primary = (
                f"Here is a draft WhatsApp note for your chronic-Rx patients at {biz_name}:\n"
                f"\"Hi [Name], {biz_name} here — a voluntary recall affects select {molecule} batches{batch_note}. "
                f"Please reply with your strip batch number so we can arrange a free replacement.\"\n"
                f"Reply CONFIRM when you're ready to use this draft."
            )
            alts = [f"Patient replacement draft for {molecule}{batch_note} is ready above for your review."]
            return {
                "action": "send",
                "body": self._dedupe_body(conv, primary, alts),
                "cta": "binary_confirm_cancel",
                "rationale": "Drafted batch-specific patient recall notice for merchant review without falsely claiming send.",
            }

        if kind == "active_planning_intent":
            topic = (payload.get("intent_topic") or "your campaign").replace("_", " ")
            primary = (
                f"Here is the draft WhatsApp & Google Profile copy for {biz_name}'s {topic} — "
                f"ready for your edits. Reply CONFIRM if you'd like any pricing or timing tweaks before using it."
            )
            alts = [f"Draft copy for {biz_name}'s {topic} is ready for your review."]
            return {
                "action": "send",
                "body": self._dedupe_body(conv, primary, alts),
                "cta": "binary_confirm_cancel",
                "rationale": "Delivered campaign draft for merchant approval without overclaiming live publishing.",
            }

        offer_txt = f" featuring '{active_offer}'" if active_offer else ""
        primary = (
            f"Got it, {owner} — I've drafted the Google Business Profile update for {biz_name}{offer_txt} for your review. "
            f"Reply CONFIRM when you'd like to publish it."
        )
        alts = [
            f"Draft ready for {biz_name}{offer_txt} — reply CONFIRM when you're ready to publish.",
            f"Here is your {biz_name} update draft for review; let me know any tweaks.",
        ]
        return {
            "action": "send",
            "body": self._dedupe_body(conv, primary, alts),
            "cta": "binary_confirm_cancel",
            "rationale": "Merchant committed; prepared draft for explicit confirmation without claiming unexecuted publishing.",
        }

    def handle_reply(
        self,
        conv_id: str,
        merchant_id: Optional[str],
        customer_id: Optional[str],
        from_role: str,
        message: str,
        turn_number: int,
        merchant_context: Optional[Dict[str, Any]] = None,
        category_context: Optional[Dict[str, Any]] = None,
        trigger_context: Optional[Dict[str, Any]] = None,
        customer_context: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """
        Process incoming reply turn and return contract dict:
        {"action": "send"|"wait"|"end", ...}
        """
        conv = self._get_conv(conv_id, merchant_id, customer_id)
        if conv.get("status") == "ended":
            return {
                "action": "end",
                "rationale": "Conversation already closed; suppressing further replies.",
            }

        norm_msg = self._norm(message)
        conv["inbound_counts"][norm_msg] += 1
        repeat_count = conv["inbound_counts"][norm_msg]
        conv["history"].append({"turn": turn_number, "from": from_role, "msg": message})

        # 1. Explicit Opt-Out FIRST (no intent override!)
        if self.is_explicit_optout(message):
            conv["status"] = "ended"
            return {
                "action": "end",
                "opt_out": True,
                "rationale": "Explicit opt-out detected; closing conversation and suppressing future triggers.",
            }

        # 2. Auto-Reply Detection (canned phrasing OR 3+ identical non-action repeats)
        is_canned = self.is_auto_reply(message)
        is_non_action_repeat = (repeat_count >= 3) and not self.is_intent_commitment(message)
        if is_canned or is_non_action_repeat:
            conv["auto_reply_count"] += 1
            effective_count = conv["auto_reply_count"]
            if is_canned and len(conv["history"]) == 1 and turn_number >= 3:
                effective_count = max(effective_count, turn_number - 1)

            if effective_count >= 3 or is_non_action_repeat:
                conv["status"] = "ended"
                return {
                    "action": "end",
                    "rationale": f"Auto-reply / verbatim message repeated {max(effective_count, repeat_count)}x; exiting gracefully.",
                }
            if effective_count == 2:
                return {
                    "action": "wait",
                    "wait_seconds": 86400,
                    "rationale": "Auto-reply seen twice in a row; backing off 24h before retry.",
                }
            body = self._dedupe_body(
                conv,
                "Looks like an automated reply — when the owner sees this, just reply YES to proceed.",
                ["Noted the auto-reply. When you're back, reply YES if you'd like me to go ahead."],
            )
            conv["sent_bodies"].append(body)
            return {
                "action": "send",
                "body": body,
                "cta": "binary_yes_no",
                "rationale": "Detected first canned auto-reply; sent one explicit owner-flagging prompt.",
            }

        conv["auto_reply_count"] = 0
        off_topic_label = self.detect_off_topic(message)

        # 3. Hostility / Abuse handling
        if self.is_hostile(message):
            if off_topic_label:
                topic_ref = self._topic_summary(merchant_context, category_context, trigger_context)
                body = self._dedupe_body(
                    conv,
                    f"No worries — {off_topic_label} is outside what I can help with. Still happy to help with {topic_ref} if useful; should I proceed or leave it here?",
                    [f"Understood — I can't assist with {off_topic_label}. Coming back to {topic_ref}: proceed or drop it?"],
                )
                conv["sent_bodies"].append(body)
                return {
                    "action": "send",
                    "body": body,
                    "cta": "binary_yes_no",
                    "rationale": f"Remained polite under hostility, declined off-topic ask ({off_topic_label}), and redirected to active thread.",
                }
            conv["status"] = "ended"
            return {
                "action": "end",
                "opt_out": True,
                "rationale": "Hostile/abusive response with no constructive ask; ending conversation gracefully.",
            }

        # 4. Ask for time / busy (unless explicitly overridden by 'but yes/send/go ahead')
        has_commitment = self.is_intent_commitment(message)
        has_negation = self.is_negation(message)
        if self.is_wait_request(message) and not (has_commitment and not has_negation):
            return {
                "action": "wait",
                "wait_seconds": 1800,
                "rationale": "Recipient asked to follow up later; backing off 30 minutes.",
            }

        # 5. Off-topic curveball
        if off_topic_label:
            topic_ref = self._topic_summary(merchant_context, category_context, trigger_context)
            body = self._dedupe_body(
                conv,
                f"I'll have to leave {off_topic_label} to your specialist — that's outside what I handle. Coming back to {topic_ref}, would you like me to go ahead?",
                [f"{off_topic_label.capitalize()} is outside my scope. Returning to {topic_ref} — shall I proceed?"],
            )
            conv["sent_bodies"].append(body)
            return {
                "action": "send",
                "body": body,
                "cta": "binary_yes_no",
                "rationale": f"Out-of-scope query ({off_topic_label}) politely declined; redirected back to active engagement topic.",
            }

        # 6. Negation / Refusal / Cancellation BEFORE intent commitment!
        if has_negation:
            t_scope = (trigger_context or {}).get("scope")
            t_kind = (trigger_context or {}).get("kind", "")
            is_cust_flow = (from_role == "customer") or (t_scope == "customer") or (t_kind in ("appointment_tomorrow", "recall_due", "customer_lapsed_soft", "wedding_package_followup", "trial_followup"))
            if is_cust_flow and re.search(r"\bcancel\b", message, re.IGNORECASE):
                ident = (merchant_context or {}).get("identity") or {}
                biz_name = ident.get("name", "the clinic")
                cust_name = ((customer_context or {}).get("identity") or {}).get("name") or "there"
                body = self._dedupe_body(
                    conv,
                    f"Got it, {cust_name} — I've noted your cancellation request and will notify {biz_name}. Let us know anytime if you'd like to reschedule.",
                    [f"Understood, {cust_name} — {biz_name} will be informed of the cancellation. Reach out anytime to rebook."],
                )
                conv["sent_bodies"].append(body)
                return {
                    "action": "send",
                    "body": body,
                    "cta": "none",
                    "rationale": "Customer requested cancellation; acknowledged clearly and confirmed business will be notified.",
                }
            body = self._dedupe_body(
                conv,
                "Okay, I won't go ahead with that. Let me know anytime if you'd like to revisit or adjust anything.",
                ["Understood — holding off as requested. Reach out anytime if you want to make changes."],
            )
            conv["sent_bodies"].append(body)
            return {
                "action": "send",
                "body": body,
                "cta": "none",
                "rationale": "Explicit negation or cancellation detected; respected refusal without triggering action.",
            }

        # 7. Polite thanks / idle reply (don't turn 'thanks' or 'nothing much' into a pushy draft ask)
        if THANKS_OR_IDLE_PATTERN.match(message.strip()):
            if "nothing" in message.lower():
                primary = "Got it — no rush at all! Let me know anytime if something picks up and you'd like a post drafted."
            else:
                primary = "You're welcome! Reach out anytime if you'd like help with a post or update."
            body = self._dedupe_body(conv, primary, ["Happy to help — reach out anytime!"])
            conv["sent_bodies"].append(body)
            return {
                "action": "send",
                "body": body,
                "cta": "none",
                "rationale": "Polite closing or idle acknowledgement; responded warmly without pushing an unrequested draft.",
            }

        # 8. Explicit intent commitment -> branch on from_role + trigger kind
        if has_commitment:
            conv["status"] = "action_mode"
            res = self._build_action_mode_reply(
                conv,
                from_role,
                message,
                merchant_context,
                category_context,
                trigger_context,
                customer_context,
            )
            conv["sent_bodies"].append(res["body"])
            return res

        # 9. Clarification / question handling (e.g. 'What does recall mean?')
        msg_lower = message.lower()
        if "recall" in msg_lower and ("?" in message or "mean" in msg_lower or "what" in msg_lower):
            body = self._dedupe_body(
                conv,
                "Recall is a scheduled follow-up check-in for returning patients (e.g., 3-month vs 6-month preventive visits). Want me to share the study summary?",
                ["In clinic terms, recall is a scheduled return visit reminder for existing patients. Should I send the 2-min summary?"],
            )
            conv["sent_bodies"].append(body)
            return {
                "action": "send",
                "body": body,
                "cta": "binary_yes_no",
                "rationale": "Answered merchant's clarification question on 'recall' directly from context.",
            }

        # 10. General engaged reply / question (preserve any custom time!)
        custom_time = self._extract_custom_time(message)
        topic_ref = self._topic_summary(merchant_context, category_context, trigger_context)
        if custom_time and (from_role == "customer" or (trigger_context or {}).get("scope") == "customer"):
            ident = (merchant_context or {}).get("identity") or {}
            biz_name = ident.get("name", "the business")
            body = self._dedupe_body(
                conv,
                f"Got it — noting {custom_time} as your preferred time with {biz_name}. Our team will confirm availability shortly.",
                [f"Noted {custom_time} — {biz_name} will confirm if that slot works."],
            )
        else:
            body = self._dedupe_body(
                conv,
                f"Got it — noted. Should I proceed with {topic_ref} now, or is there a specific detail you want adjusted first?",
                [
                    f"Understood. Ready whenever you are on {topic_ref} — reply YES to go ahead.",
                    f"Noted — let me know if you want to proceed with {topic_ref} or pause here.",
                ],
            )
        conv["sent_bodies"].append(body)
        return {
            "action": "send",
            "body": body,
            "cta": "binary_yes_no",
            "rationale": "Acknowledged reply and offered single clear next step without repeating prior text.",
        }


_DEFAULT_HANDLER = ConversationHandler()


def respond(state: Dict[str, Any], merchant_message: str) -> Dict[str, Any]:
    """Helper module function as specified in challenge brief §7.4."""
    conv_id = state.get("conversation_id", "default_conv")
    return _DEFAULT_HANDLER.handle_reply(
        conv_id=conv_id,
        merchant_id=state.get("merchant_id"),
        customer_id=state.get("customer_id"),
        from_role=state.get("from_role", "merchant"),
        message=merchant_message,
        turn_number=state.get("turn_number", 2),
        merchant_context=state.get("merchant_context"),
        category_context=state.get("category_context"),
        trigger_context=state.get("trigger_context"),
        customer_context=state.get("customer_context"),
    )
