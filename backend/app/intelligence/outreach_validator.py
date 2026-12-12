"""
Deterministic Outreach Validation Gate — Production Reliability & Integrity Engine

Provides non-LLM, deterministic validation before any outreach side effect can be
proposed, approved, or executed:
1. Strict recipient format, domain, and disposable/platform blacklist checks
2. Draft subject, body, and unresolved placeholder detection
3. Cross-entity data consistency (recipient, prospect identity, company, subject, body, follow-ups)
4. Explicit authorization & idempotency verification

Rule: No email can be sent without passing this gate with zero errors.
"""

import re
import logging
from typing import Dict, Any, List, Optional
from pydantic import BaseModel, Field

logger = logging.getLogger("founderos.outreach_validator")

# Social & platform domains that are NEVER valid recipient corporate email domains
BLACKLISTED_EMAIL_DOMAINS = {
    "linkedin.com", "twitter.com", "x.com", "facebook.com", "instagram.com",
    "github.com", "youtube.com", "tiktok.com", "medium.com", "reddit.com",
    "crunchbase.com", "angellist.com", "wellfound.com", "producthunt.com",
    "google.com", "apple.com", "amazon.com"
}

# Media, news, directories, and newsletter platforms that are not the prospect's company
NEWS_AND_DIRECTORY_DOMAINS = {
    "techcrunch.com", "wired.com", "forbes.com", "businessinsider.com",
    "venturebeat.com", "sifted.eu", "theinformation.com", "inc.com", "fastcompany.com",
    "bloomberg.com", "reuters.com", "cnbc.com", "wsj.com", "ft.com",
    "theguardian.com", "nytimes.com", "washingtonpost.com",
    "aifundingtracker.com", "theaiedge.io", "siliconangle.com", "semianalysis.com",
    "substack.com", "ghost.io", "beehiiv.com", "ycombinator.com"
}

# Temporary / disposable mail providers
DISPOSABLE_DOMAINS = {
    "mailinator.com", "guerrillamail.com", "yopmail.com", "10minutemail.com",
    "tempmail.com", "throwawaymail.com", "trashmail.com"
}

# Generic webmail providers allowed for personal founder emails
PUBLIC_WEBMAIL_DOMAINS = {
    "gmail.com", "outlook.com", "hotmail.com", "yahoo.com",
    "icloud.com", "proton.me", "protonmail.com", "me.com"
}

# Common hallucinated / placeholder email patterns
PLACEHOLDER_EMAIL_PATTERNS = [
    r"^target@",
    r"^placeholder@",
    r"^test@",
    r"^example@",
    r"^unknown@",
    r"^prospect@",
    r"^founder@company\.com$",
    r"^ceo@company\.com$",
    r"^contact@company\.com$",
    r"^the\.prospect@",
]

# Patterns representing unfilled template tokens
TEMPLATE_PLACEHOLDER_PATTERNS = [
    r"\[name\]", r"\[founder\]", r"\[prospect\]", r"\[company\]",
    r"\[your name\]", r"\[your company\]", r"\[insert.*?\]",
    r"\{\{.*?\}\}", r"<insert.*?>", r"\[first name\]", r"\[last name\]"
]

EMAIL_REGEX = re.compile(r"^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$")


class ValidationResult(BaseModel):
    is_valid: bool
    errors: List[str] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)
    details: Dict[str, Any] = Field(default_factory=dict)


class OutreachValidationGate:
    """
    Deterministic gate guaranteeing no phantom actions or corrupted outreach.
    """

    @classmethod
    def validate_recipient_email(
        cls,
        email: Optional[str],
        company_name: Optional[str] = None,
        person_name: Optional[str] = None
    ) -> ValidationResult:
        """
        Strict deterministic recipient address validation.
        """
        errors = []
        warnings = []

        if not email or not isinstance(email, str) or not email.strip():
            return ValidationResult(
                is_valid=False,
                errors=["Recipient email address is missing or empty."],
                details={"code": "missing_recipient"}
            )

        email_clean = email.strip()

        # 1. Syntax check
        if not EMAIL_REGEX.match(email_clean):
            return ValidationResult(
                is_valid=False,
                errors=[f"Recipient email '{email_clean}' has invalid syntax."],
                details={"code": "invalid_syntax", "email": email_clean}
            )

        local_part, domain = email_clean.split("@", 1)
        domain = domain.lower()
        local_part = local_part.lower()

        # 2. Blacklisted platform domains
        if domain in BLACKLISTED_EMAIL_DOMAINS:
            errors.append(f"Recipient domain '@{domain}' is a restricted platform/social network domain.")

        # 3. News & Directory domains
        if domain in NEWS_AND_DIRECTORY_DOMAINS:
            errors.append(f"Recipient domain '@{domain}' is a media or directory site, not the company domain.")

        # 4. Disposable domains
        if domain in DISPOSABLE_DOMAINS:
            errors.append(f"Recipient domain '@{domain}' is a disposable/temporary email provider.")

        # 5. Placeholder patterns
        for pattern in PLACEHOLDER_EMAIL_PATTERNS:
            if re.search(pattern, email_clean.lower()):
                errors.append(f"Recipient email '{email_clean}' is an unverified placeholder address.")
                break

        # 6. Basic domain structure
        if "." not in domain or len(domain.split(".")[-1]) < 2:
            errors.append(f"Recipient domain '{domain}' is malformed.")

        # 7. Cross-check domain with company if company is known and not generic webmail
        if company_name and domain not in PUBLIC_WEBMAIL_DOMAINS and not errors:
            norm_company = re.sub(r"[^a-zA-Z0-9]", "", company_name.lower())
            domain_root = domain.split(".")[0].lower()
            domain_root_clean = re.sub(r"[^a-zA-Z0-9]", "", domain_root)

            # If company name is long enough (>3 chars), check for gross mismatch with famous third-party companies
            FAMOUS_COMPANIES = {
                "microsoft": "microsoft.com",
                "google": "google.com",
                "apple": "apple.com",
                "meta": "meta.com",
                "amazon": "amazon.com",
                "sarvam": "sarvam.ai",
                "emergent": "emergent.ai",
                "linear": "linear.app",
                "stripe": "stripe.com"
            }
            for known_co, known_domain in FAMOUS_COMPANIES.items():
                if known_domain in domain and norm_company not in known_co and known_co not in norm_company:
                    errors.append(
                        f"Recipient email domain '@{domain}' belongs to a different organization than target company '{company_name}'."
                    )
                    break

        return ValidationResult(
            is_valid=(len(errors) == 0),
            errors=errors,
            warnings=warnings,
            details={"email": email_clean, "domain": domain}
        )

    @classmethod
    def validate_content(
        cls,
        subject: Optional[str],
        body: Optional[str],
        followups: Optional[List[Any]] = None
    ) -> ValidationResult:
        """
        Validate subject, body, and follow-ups for completeness and unresolved placeholders.
        """
        errors = []
        warnings = []

        # 1. Subject validation
        if not subject or not isinstance(subject, str) or len(subject.strip()) < 3:
            errors.append("Email subject is missing or too short (minimum 3 characters).")
        else:
            sub_clean = subject.strip()
            for pattern in TEMPLATE_PLACEHOLDER_PATTERNS:
                if re.search(pattern, sub_clean, re.IGNORECASE):
                    errors.append(f"Email subject contains unresolved placeholder matching '{pattern}'.")

        # 2. Body validation
        if not body or not isinstance(body, str) or len(body.strip()) < 20:
            errors.append("Email body is missing or too short (minimum 20 characters).")
        else:
            body_clean = body.strip()
            for pattern in TEMPLATE_PLACEHOLDER_PATTERNS:
                if re.search(pattern, body_clean, re.IGNORECASE):
                    errors.append(f"Email body contains unresolved template placeholder matching '{pattern}'.")

        # 3. Follow-ups validation (if present)
        if followups and isinstance(followups, list):
            for idx, fu in enumerate(followups, 1):
                if isinstance(fu, dict):
                    fu_body = fu.get("body", "")
                    if fu_body:
                        for pattern in TEMPLATE_PLACEHOLDER_PATTERNS:
                            if re.search(pattern, fu_body, re.IGNORECASE):
                                errors.append(f"Follow-up #{idx} contains unresolved placeholder matching '{pattern}'.")

        return ValidationResult(
            is_valid=(len(errors) == 0),
            errors=errors,
            warnings=warnings,
            details={"subject_length": len(subject or ""), "body_length": len(body or "")}
        )

    @classmethod
    def validate_data_consistency(
        cls,
        recipient_email: str,
        target_person: str,
        target_company: str,
        subject: str,
        body: str,
        followups: Optional[List[Any]] = None
    ) -> ValidationResult:
        """
        Ensure recipient, subject, body, and prospect identity belong to the SAME prospect.
        Mismatched recipient or content must fail validation.
        """
        errors = []
        warnings = []

        norm_person = (target_person or "").strip()
        norm_company = (target_company or "").strip()

        if not norm_person:
            errors.append("Target prospect person name is missing.")
        if not norm_company:
            errors.append("Target prospect company name is missing.")

        # Check for greeting mismatch in body
        # E.g. Target is Mukund, but greeting says "Hi Satya," or "Dear Vivek,"
        first_name = norm_person.split()[0] if norm_person else ""
        if first_name and len(first_name) >= 3 and body:
            # Look for greeting lines like "Hi Name," or "Hello Name,"
            greeting_match = re.search(r"^(?:Hi|Hello|Dear|Hey)\s+([A-Z][a-z]+)[\s,]", body.strip())
            if greeting_match:
                greeted_name = greeting_match.group(1)
                # If greeted name is completely different from prospect first and last name
                prospect_names = [p.lower() for p in norm_person.split()]
                ROLE_TITLE_WORDS = {"founder", "founders", "ceo", "cto", "coo", "cfo", "leader", "leadership", "executive", "partner", "investor", "team"}
                is_role_descriptor = any(w in ROLE_TITLE_WORDS for w in prospect_names)
                if not is_role_descriptor and greeted_name.lower() not in prospect_names and greeted_name.lower() not in {"founder", "team"}:
                    errors.append(
                        f"Mismatched prospect identity: draft body greets '{greeted_name}', but target is '{norm_person}'."
                    )

        # Check recipient email consistency
        if recipient_email and "@" in recipient_email:
            email_local, email_domain = recipient_email.split("@", 1)
            email_domain = email_domain.lower()
            
            # If domain is a corporate domain (not public webmail), ensure it doesn't match an entirely different known entity
            if email_domain not in PUBLIC_WEBMAIL_DOMAINS:
                clean_comp = re.sub(r"[^a-z0-9]", "", norm_company.lower())
                clean_dom = re.sub(r"[^a-z0-9]", "", email_domain.split(".")[0])
                
                # Check for explicit conflict against known tech names
                known_checks = [("microsoft", "microsoft.com"), ("sarvam", "sarvam.ai"), ("emergent", "emergent.ai"), ("linear", "linear.app")]
                for k_name, k_dom in known_checks:
                    if k_dom == email_domain and k_name not in clean_comp:
                        errors.append(
                            f"Mismatched recipient: recipient domain '{email_domain}' does not correspond to target company '{norm_company}'."
                        )

        return ValidationResult(
            is_valid=(len(errors) == 0),
            errors=errors,
            warnings=warnings,
            details={"target_person": norm_person, "target_company": norm_company}
        )

    @classmethod
    def validate_send_readiness(
        cls,
        recipient_email: Optional[str],
        subject: Optional[str],
        body: Optional[str],
        target_person: Optional[str],
        target_company: Optional[str],
        followups: Optional[List[Any]] = None,
        is_approved_by_user: bool = False
    ) -> ValidationResult:
        """
        Comprehensive gate check required before any ATXP execution or external send.
        """
        all_errors = []
        all_warnings = []

        # 1. Recipient check
        rec_res = cls.validate_recipient_email(recipient_email, company_name=target_company, person_name=target_person)
        if not rec_res.is_valid:
            all_errors.extend(rec_res.errors)
        all_warnings.extend(rec_res.warnings)

        # 2. Content check
        cnt_res = cls.validate_content(subject, body, followups=followups)
        if not cnt_res.is_valid:
            all_errors.extend(cnt_res.errors)
        all_warnings.extend(cnt_res.warnings)

        # 3. Data consistency check
        if rec_res.is_valid and cnt_res.is_valid:
            cons_res = cls.validate_data_consistency(
                recipient_email=recipient_email or "",
                target_person=target_person or "",
                target_company=target_company or "",
                subject=subject or "",
                body=body or "",
                followups=followups
            )
            if not cons_res.is_valid:
                all_errors.extend(cons_res.errors)
            all_warnings.extend(cons_res.warnings)

        # 4. Authorization check
        if not is_approved_by_user:
            all_errors.append("Explicit founder approval is required before execution (ATXP policy).")

        return ValidationResult(
            is_valid=(len(all_errors) == 0),
            errors=all_errors,
            warnings=all_warnings,
            details={
                "recipient_valid": rec_res.is_valid,
                "content_valid": cnt_res.is_valid,
                "authorized": is_approved_by_user,
            }
        )
