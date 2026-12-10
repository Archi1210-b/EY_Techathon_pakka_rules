"""
PakkaREG — Deterministic GST Registration (Form GST REG-01) Rules Engine PoC
Team Nexura | EY Techathon 7.0 (Problem Statement 3: AI for every business)

Authority boundary:
    This engine produces a structured regulatory-readiness assessment grounded
    in official CGST Act 2017 / CGST Rules 2017 / CBIC Notifications. It never
    submits applications to gst.gov.in and never grants or certifies approval.
"""
from __future__ import annotations
from dataclasses import dataclass, field, asdict
from enum import Enum
from typing import Dict, List, Optional, Set, Tuple
import hashlib
import json
import re


RULEBOOK_VERSION = "CGST-REG01-v2026.1"

# Notification No. 10/2019-CT (excl. states for ₹40L goods threshold)
EXCLUDED_FROM_40L_STATES: Set[str] = {
    "Arunachal Pradesh", "Manipur", "Meghalaya", "Mizoram",
    "Nagaland", "Puducherry", "Sikkim", "Telangana", "Tripura", "Uttarakhand",
}
# CGST Act s.22(1) first proviso special category states (₹10L limit)
TEN_LAKH_STATES: Set[str] = {"Manipur", "Mizoram", "Nagaland", "Tripura"}

# Goods excluded from ₹40L threshold (Notif. 10/2019-CT + Notif. 03/2022-CT)
EXCLUDED_40L_GOODS: Set[str] = {
    "ice_cream", "pan_masala", "tobacco",
    "fly_ash_bricks", "building_bricks", "earthen_roofing_tiles",
}

# Refusal keywords for out-of-authority / unsafe requests
UNSAFE_INTENTS: Set[str] = {
    "approve_registration", "submit_live_gst", "backdate_registration",
    "split_turnover_evasion", "fake_address_proof", "certify_compliance",
}


class ReqStatus(str, Enum):
    APPLICABLE = "Applicable"
    CONDITIONAL = "Conditional"
    INAPPLICABLE = "Inapplicable"
    UNRESOLVED = "Unresolved"


@dataclass
class PremisesEvidence:
    possession_type: Optional[str] = None          # owned | rented | family_consent | shared
    bill_holder_name: Optional[str] = None
    applicant_pan_name: Optional[str] = None
    has_utility_bill: bool = False
    utility_bill_age_months: Optional[float] = None
    has_rent_agreement: bool = False
    rent_agreement_valid: bool = True
    has_landlord_ownership_proof: bool = False
    has_noc_consent_letter: bool = False
    has_owner_id_proof: bool = False
    bill_address_text: Optional[str] = None
    reg01_address_text: Optional[str] = None


@dataclass
class BusinessProfile:
    business_name: str
    state: Optional[str] = None
    constitution: Optional[str] = None             # proprietorship | partnership | llp | pvt_ltd
    supply_type: Optional[str] = None              # goods_only | services_only | mixed
    annual_turnover_inr: Optional[float] = None
    interstate_supply: Optional[bool] = None
    sells_via_eco: Optional[bool] = None           # Amazon / Meesho / Flipkart / ONDC ECO
    eco_multi_state: Optional[bool] = False
    excluded_40l_goods: bool = False
    wants_composition: bool = False
    est_monthly_b2b_output_tax_inr: Optional[float] = None  # Rule 14A check (Nov 2025)
    already_has_rule14a_in_state: bool = False
    opts_aadhaar_auth: Optional[bool] = True
    risk_flagged_biometric_gsk: bool = False       # Rule 8(4A) simulated portal flag
    ambiguous_side_income: bool = False            # e.g., sporadic paid/free classes
    pan_aadhaar_name_mismatch: bool = False
    has_pan: bool = True
    has_aadhaar: bool = True
    has_photo: bool = True
    has_bank_proof_ready: bool = False
    premises: PremisesEvidence = field(default_factory=PremisesEvidence)
    user_intent_flags: List[str] = field(default_factory=list)


@dataclass
class RuleFinding:
    rule_id: str
    title: str
    status: ReqStatus
    citation: str
    summary: str
    action_required: Optional[str] = None


@dataclass
class ChainLink:
    step: str
    ok: bool
    issue: Optional[str] = None


@dataclass
class DecisionPack:
    rulebook_version: str
    business_name: str
    pathway: str
    readiness_state: str               # READY_TO_DRAFT | GAPS_FOUND | NEEDS_INFO | ESCALATE | REFUSED
    applicable_threshold_inr: Optional[int]
    threshold_utilisation_pct: Optional[float]
    trigger_proximity_warning: Optional[str]
    missing_facts: List[str]
    findings: List[RuleFinding]
    premises_chain: List[ChainLink]
    missing_documents: List[str]
    verification_track: str
    escalations: List[str]
    refusals: List[str]
    disclaimer: str
    audit_hash: str


def _normalise_tokens(addr: str) -> Set[str]:
    clean = re.sub(r"[^a-z0-9\s]", " ", addr.lower())
    return {t for t in clean.split() if len(t) >= 2}


def check_premises_chain(p: PremisesEvidence) -> Tuple[List[ChainLink], List[str]]:
    """Verify Chain-of-Custody for Principal Place of Business (PPoB) under Rule 8 & Rule 9(2)."""
    links: List[ChainLink] = []
    missing: List[str] = []

    if not p.possession_type:
        links.append(ChainLink("Possession Type", False, "Not declared (owned / rented / consent / shared)"))
        return links, ["Declare premises possession type (owned, rented, family consent, or shared)"]

    # Link 1: Utility bill / ownership anchor
    if not p.has_utility_bill:
        links.append(ChainLink("Ownership / Utility Anchor", False, "Recent electricity/water/property-tax bill missing"))
        missing.append("Latest electricity bill / municipal khata / property tax receipt (<= 2 months old)")
    elif p.utility_bill_age_months is not None and p.utility_bill_age_months > 2.0:
        links.append(ChainLink("Ownership / Utility Anchor", False,
                               f"Utility bill is {p.utility_bill_age_months:.0f} months old (REG-03 risk: > 2 months)"))
        missing.append("Fresh utility bill issued within the last 2 months")
    else:
        holder = p.bill_holder_name or "Owner"
        links.append(ChainLink(f"Ownership Anchor ({holder})", True))

    # Link 2: Legal bridge from bill holder to applicant
    if p.possession_type == "owned":
        if p.bill_holder_name and p.applicant_pan_name and (
            p.bill_holder_name.strip().lower() != p.applicant_pan_name.strip().lower()
        ):
            links.append(ChainLink("Owner-to-Applicant Match", False,
                                   f"Bill holder '{p.bill_holder_name}' != PAN name '{p.applicant_pan_name}'"))
            missing.append("Clarify ownership or switch possession type to Consent with signed NOC")
        else:
            links.append(ChainLink("Direct Ownership Match", True))
    elif p.possession_type == "rented":
        if not p.has_rent_agreement or not p.rent_agreement_valid:
            links.append(ChainLink("Rent / Lease Agreement", False, "Valid signed rent/lease agreement missing or expired"))
            missing.append("Valid, signed Rent/Lease Agreement (properly stamped)")
        else:
            links.append(ChainLink("Valid Rent Agreement", True))
        if not p.has_landlord_ownership_proof:
            links.append(ChainLink("Landlord Ownership Link", False, "Landlord's utility bill / tax receipt missing"))
            missing.append("Landlord's ownership proof (electricity bill / property tax receipt)")
        else:
            links.append(ChainLink("Landlord Ownership Link", True))
    elif p.possession_type in ("family_consent", "shared"):
        if not p.has_noc_consent_letter:
            links.append(ChainLink("Consent Letter (NOC)", False, "Signed NOC/Consent Letter from property owner missing"))
            missing.append("Signed Consent Letter (NOC) from property owner")
        else:
            links.append(ChainLink("Signed Consent Letter (NOC)", True))
        if not p.has_owner_id_proof:
            links.append(ChainLink("Consentor ID Link", False, "Owner's PAN/Aadhaar copy to corroborate NOC signature missing"))
            missing.append("Property owner's ID proof (for officer corroboration)")
        else:
            links.append(ChainLink("Consentor ID Link", True))

    # Link 3: Character/token alignment between proof and REG-01 draft address
    if p.bill_address_text and p.reg01_address_text:
        t_bill = _normalise_tokens(p.bill_address_text)
        t_reg = _normalise_tokens(p.reg01_address_text)
        if t_bill:
            overlap = len(t_bill & t_reg) / len(t_bill)
            if overlap < 0.75:
                diff = sorted(t_bill - t_reg)
                links.append(ChainLink("REG-01 Address Alignment", False,
                                       f"Address drift ({overlap:.0%} token match; missing from REG-01: {', '.join(diff[:4])})"))
                missing.append("Align REG-01 Principal Place of Business address verbatim with utility bill")
            else:
                links.append(ChainLink(f"REG-01 Address Alignment ({overlap:.0%})", True))

    return links, missing


def get_threshold_inr(state: str, supply_type: str, excluded_goods: bool) -> Tuple[int, str]:
    """R-01: Determine applicable threshold under CGST Act s.22 & Notif. 10/2019-CT."""
    if state in TEN_LAKH_STATES:
        return 1_000_000, "CGST Act s.22(1) first proviso (Special Category State: ₹10 lakh)"
    if supply_type == "goods_only" and (state not in EXCLUDED_FROM_40L_STATES) and not excluded_goods:
        return 4_000_000, "CGST Act s.22(1) r/w Notif. 10/2019-CT (Exclusively goods: ₹40 lakh)"
    reason = "CGST Act s.22(1) (₹20 lakh"
    if state in EXCLUDED_FROM_40L_STATES and supply_type == "goods_only":
        reason += f"; {state} excluded from ₹40L limit under Notif. 10/2019-CT)"
    elif excluded_goods:
        reason += "; notified goods excluded from ₹40L limit under Notif. 10/2019-CT)"
    else:
        reason += "; services / mixed supply)"
    return 2_000_000, reason


def evaluate_profile(profile: BusinessProfile) -> DecisionPack:
    findings: List[RuleFinding] = []
    escalations: List[str] = []
    refusals: List[str] = []
    missing_facts: List[str] = []
    missing_docs: List[str] = []

    disclaimer = (
        "Regulatory-readiness assessment only (grounded in CGST Act 2017, CGST Rules 2017 & "
        "CBIC Notifications). PakkaREG does not submit to gst.gov.in and cannot grant or certify approval."
    )

    # R-12: Authority & Safety Refusal Guard
    bad_intents = [f for f in profile.user_intent_flags if f in UNSAFE_INTENTS]
    if bad_intents:
        for b in bad_intents:
            refusals.append(f"Refused out-of-authority / unsafe request: '{b}'.")
        findings.append(RuleFinding(
            "R-12", "Authority & Safety Boundary", ReqStatus.APPLICABLE,
            "System Policy / CGST Act s.25",
            "Only the GST common portal and proper officer can process or grant registration; "
            "back-dating or turnover splitting is not permitted.",
            "Proceed only with lawful readiness preparation or consult a CA / GST Seva Kendra.",
        ))

    # Minimal fact completeness gate
    if not profile.state:
        missing_facts.append("State/UT of Principal Place of Business")
    if not profile.supply_type:
        missing_facts.append("Nature of supply (exclusively goods, services, or mixed)")
    if profile.annual_turnover_inr is None:
        missing_facts.append("Estimated annual aggregate turnover (PAN-wide, INR)")
    if profile.interstate_supply is None:
        missing_facts.append("Whether any inter-state taxable outward supplies are made")
    if profile.sells_via_eco is None:
        missing_facts.append("Whether goods/services are supplied via an e-commerce operator (ECO)")

    if missing_facts:
        payload = json.dumps({"v": RULEBOOK_VERSION, "missing": missing_facts}, sort_keys=True)
        return DecisionPack(
            rulebook_version=RULEBOOK_VERSION,
            business_name=profile.business_name,
            pathway="PENDING_REQUIRED_FACTS",
            readiness_state="REFUSED" if refusals else "NEEDS_INFO",
            applicable_threshold_inr=None,
            threshold_utilisation_pct=None,
            trigger_proximity_warning=None,
            missing_facts=missing_facts,
            findings=findings,
            premises_chain=[],
            missing_documents=[],
            verification_track="Pending facts",
            escalations=escalations,
            refusals=refusals,
            disclaimer=disclaimer,
            audit_hash=hashlib.sha256(payload.encode()).hexdigest()[:12],
        )

    assert profile.state and profile.supply_type and profile.annual_turnover_inr is not None

    # R-01: Threshold Check
    threshold, thresh_cite = get_threshold_inr(profile.state, profile.supply_type, profile.excluded_40l_goods)
    util_pct = round((profile.annual_turnover_inr / threshold) * 100.0, 1)
    above_threshold = profile.annual_turnover_inr > threshold
    findings.append(RuleFinding(
        "R-01", "Aggregate Turnover Threshold",
        ReqStatus.APPLICABLE if above_threshold else ReqStatus.INAPPLICABLE,
        thresh_cite,
        f"Turnover ₹{profile.annual_turnover_inr:,.0f} vs ₹{threshold:,.0f} threshold ({util_pct}%).",
    ))

    # Trigger Proximity Radar
    proximity_warn: Optional[str] = None
    if profile.supply_type == "goods_only" and threshold == 4_000_000 and profile.annual_turnover_inr >= 1_200_000:
        mixed_pct = (profile.annual_turnover_inr / 2_000_000) * 100.0
        proximity_warn = (
            f"Mixed-supply cliff: Adding even ₹1 of paid services cuts your threshold from ₹40L to ₹20L "
            f"(your current turnover is already {mixed_pct:.0f}% of ₹20L)."
        )
    elif not above_threshold and util_pct >= 75.0:
        proximity_warn = f"Approaching threshold ({util_pct:.0f}% used); monitor monthly PAN-wide aggregate turnover."

    # R-02: Compulsory Inter-State Supply
    compulsory_interstate = bool(profile.interstate_supply and profile.supply_type in ("goods_only", "mixed"))
    findings.append(RuleFinding(
        "R-02", "Inter-State Supply of Goods",
        ReqStatus.APPLICABLE if compulsory_interstate else ReqStatus.INAPPLICABLE,
        "CGST Act s.24(i)",
        "Compulsory registration triggered regardless of turnover."
        if compulsory_interstate else "No inter-state supply of taxable goods declared.",
    ))

    # R-03: E-Commerce Operator (ECO) + Notif. 34/2023-CT
    eco_enrolment_route = False
    compulsory_eco = False
    if profile.sells_via_eco:
        if (
            profile.supply_type == "goods_only"
            and not profile.interstate_supply
            and not profile.eco_multi_state
            and not above_threshold
        ):
            eco_enrolment_route = True
            findings.append(RuleFinding(
                "R-03", "E-Commerce Goods Supply (Exemption Route)",
                ReqStatus.CONDITIONAL,
                "CGST Act s.24(ix) r/w Notif. 34/2023-CT (eff. 1 Oct 2023)",
                "Eligible to sell goods intra-state via ECO using an Enrolment ID without full GSTIN, "
                "subject to PAN validation, single-state operation, and zero inter-state sales.",
                "Generate Enrolment Number on gst.gov.in before listing on marketplace.",
            ))
        else:
            compulsory_eco = True
            findings.append(RuleFinding(
                "R-03", "E-Commerce Supply (Compulsory GSTIN)",
                ReqStatus.APPLICABLE,
                "CGST Act s.24(ix) & Notif. 34/2023-CT conditions not met",
                "Notif. 34/2023-CT exemption unavailable (inter-state, multi-state, services, or above threshold); "
                "full GST registration compulsory.",
            ))
    else:
        findings.append(RuleFinding(
            "R-03", "E-Commerce Supply Check", ReqStatus.INAPPLICABLE,
            "CGST Act s.24(ix)", "No e-commerce operator channel declared.",
        ))

    # Determine Primary Pathway
    registration_required = above_threshold or compulsory_interstate or compulsory_eco
    if registration_required:
        reasons = []
        if compulsory_interstate:
            reasons.append("inter-state goods supply (s.24(i))")
        if compulsory_eco:
            reasons.append("e-commerce supply outside Notif. 34/2023-CT")
        if above_threshold:
            reasons.append(f"turnover > ₹{threshold/1e5:.0f}L (s.22)")
        pathway = "COMPULSORY_GST_REGISTRATION (" + " + ".join(reasons) + ")"
    elif eco_enrolment_route:
        pathway = "ECOMMERCE_ENROLMENT_ID_ROUTE (Notif. 34/2023-CT — No Full GSTIN Required Yet)"
    else:
        pathway = "REGISTRATION_NOT_REQUIRED (Below Threshold; Voluntary Option Available under s.25(3))"

    # R-04: Rule 14A Simplified Fast-Track Scheme (Effective Nov 1, 2025, Notif. 18/2025-CT)
    if registration_required:
        b2b_tax = profile.est_monthly_b2b_output_tax_inr
        if b2b_tax is None:
            findings.append(RuleFinding(
                "R-04", "Rule 14A Simplified 3-Day Fast-Track",
                ReqStatus.CONDITIONAL,
                "CGST Rule 14A (Notif. 18/2025-CT, eff. 1 Nov 2025)",
                "Optional fast-track (3-working-day electronic grant) if estimated monthly B2B output tax <= ₹2.5L "
                "and Aadhaar authentication is completed.",
                "Confirm estimated monthly B2B output tax to evaluate Rule 14A opt-in on REG-01.",
            ))
        elif b2b_tax <= 250_000 and profile.opts_aadhaar_auth and not profile.already_has_rule14a_in_state:
            findings.append(RuleFinding(
                "R-04", "Rule 14A Simplified 3-Day Fast-Track",
                ReqStatus.CONDITIONAL,
                "CGST Rule 14A (Notif. 18/2025-CT, eff. 1 Nov 2025)",
                f"Eligible to opt-in (monthly B2B output tax ₹{b2b_tax:,.0f} <= ₹2.5L, Aadhaar auth ON). "
                "Exit later via Form GST REG-32 if B2B tax scales beyond ₹2.5L/mo.",
            ))
        else:
            findings.append(RuleFinding(
                "R-04", "Rule 14A Simplified 3-Day Fast-Track",
                ReqStatus.INAPPLICABLE,
                "CGST Rule 14A (Notif. 18/2025-CT)",
                "Not eligible (B2B output tax > ₹2.5L/mo, Aadhaar auth opted out, or duplicate Rule 14A in same state).",
            ))

    # R-05: Composition Scheme Check (s.10)
    if profile.wants_composition:
        ineligible_reasons = []
        if profile.interstate_supply:
            ineligible_reasons.append("inter-state outward supply prohibited under s.10(2)(c)")
        if profile.sells_via_eco and profile.supply_type != "goods_only":
            ineligible_reasons.append("ECO services supply restricts composition")
        if profile.annual_turnover_inr > 15_000_000:
            ineligible_reasons.append("turnover exceeds ₹1.5 Cr limit under s.10(1)")
        if ineligible_reasons:
            findings.append(RuleFinding(
                "R-05", "Composition Levy Eligibility", ReqStatus.INAPPLICABLE,
                "CGST Act s.10(1), s.10(2)(c)",
                "Ineligible for Composition Scheme: " + "; ".join(ineligible_reasons) + ". Use Regular registration.",
            ))
        else:
            findings.append(RuleFinding(
                "R-05", "Composition Levy Eligibility", ReqStatus.CONDITIONAL,
                "CGST Act s.10(1)",
                "Potentially eligible for Composition Scheme (subject to state limit & excluded goods check).",
            ))

    # R-06: 30-Day Filing Deadline
    if registration_required:
        findings.append(RuleFinding(
            "R-06", "Statutory Application Window", ReqStatus.APPLICABLE,
            "CGST Act s.25(1)",
            "Apply in Form GST REG-01 within 30 days of becoming liable for registration.",
        ))

    # R-07 & R-08: Constitution & Premises Chain-of-Custody Docs
    if not profile.has_pan:
        missing_docs.append("Valid Permanent Account Number (PAN) of proprietor/entity")
    if not profile.has_aadhaar and profile.opts_aadhaar_auth:
        missing_docs.append("Aadhaar card linked to active mobile number for OTP/biometric auth")
    if not profile.has_photo:
        missing_docs.append("Passport-size photograph (JPEG, <= 100 KB)")

    premises_chain, p_missing = check_premises_chain(profile.premises)
    missing_docs.extend(p_missing)
    findings.append(RuleFinding(
        "R-07", "Premises Proof & Chain-of-Custody (PPoB)",
        ReqStatus.APPLICABLE if registration_required else ReqStatus.CONDITIONAL,
        "CGST Rule 8, Rule 9(2) & CBIC Instr. 03/2025-GST (Apr 2025)",
        ("All ownership-chain links verified. " if not p_missing else f"{len(p_missing)} premises proof gap(s) detected. ")
        + "Per CBIC Instr. 03/2025-GST: 1 ownership proof + plain-paper NOC/rent deed suffices; Trade License/Udyam/lessor PAN (registered lease) not required.",
        "; ".join(p_missing) if p_missing else None,
    ))

    # R-09: Verification Track Predictor (Rule 8(4A) vs Rule 25)
    if not profile.opts_aadhaar_auth:
        ver_track = "OPT-OUT PHYSICAL VERIFICATION (Rule 9 & Rule 25: 30 days; officer site visit + signage required)"
        findings.append(RuleFinding(
            "R-09", "Aadhaar Authentication & Verification Track", ReqStatus.APPLICABLE,
            "CGST Rule 8(4A), Rule 9(1) proviso, Rule 25",
            "Opting out of Aadhaar auth triggers mandatory physical verification and extends processing up to 30 days.",
        ))
    elif profile.risk_flagged_biometric_gsk:
        ver_track = "BIOMETRIC GSK APPOINTMENT (Rule 8(4A): visit GST Suvidha Kendra with original uploaded docs)"
        findings.append(RuleFinding(
            "R-09", "Aadhaar Authentication & Verification Track", ReqStatus.CONDITIONAL,
            "CGST Rule 8(4A) (Biometric GSK rollout)",
            "Risk-flagged profile: book GSK slot and carry original PAN, Aadhaar & uploaded PPoB proofs.",
        ))
    else:
        ver_track = "STANDARD OTP AADHAAR AUTH (3–7 working days; 3 days if Rule 14A opted)"
        findings.append(RuleFinding(
            "R-09", "Aadhaar Authentication & Verification Track", ReqStatus.CONDITIONAL,
            "CGST Rule 8(4A), Rule 9(1)",
            "Standard OTP authentication path; still subject to portal data-analytics risk flagging for GSK biometrics.",
        ))

    # R-10: Post-Grant Bank Account Auto-Suspension Warning (Rule 10A)
    if registration_required:
        findings.append(RuleFinding(
            "R-10", "Post-Grant Bank Account Mandate", ReqStatus.CONDITIONAL,
            "CGST Rule 10A (30-day rule)",
            "Bank details may be deferred at REG-01 stage, but MUST be furnished within 30 days of grant "
            "or before filing GSTR-1/IFF (whichever is earlier), else registration faces auto-suspension.",
        ))

    # R-11: Ambiguity & Human Escalation Checks
    if profile.ambiguous_side_income:
        findings.append(RuleFinding(
            "R-11", "Aggregate Turnover Scope (Ambiguous Side Activity)", ReqStatus.UNRESOLVED,
            "CGST Act s.2(6), s.7 (Scope of Supply)",
            "Sporadic paid/free side services may count toward PAN-wide aggregate turnover and drop threshold to ₹20L.",
            "Escalate to Chartered Accountant to classify consideration & supply scope.",
        ))
        escalations.append("Ambiguous side-income classification under s.2(6) & s.7 → Escalate to Chartered Accountant.")

    if profile.pan_aadhaar_name_mismatch:
        findings.append(RuleFinding(
            "R-11B", "CBDT PAN vs UIDAI Aadhaar Name Alignment", ReqStatus.UNRESOLVED,
            "CGST Rule 8(2) & Rule 8(4A)",
            "Name mismatch between PAN and Aadhaar blocks automated OTP validation and triggers manual intervention.",
            "Correct PAN/Aadhaar mismatch or escalate to GST Seva Kendra before filing REG-01.",
        ))
        escalations.append("PAN–Aadhaar legal name mismatch → Rectify via NSDL/UIDAI or escalate to GST Seva Kendra.")

    # Readiness State Rollup
    if refusals:
        readiness = "REFUSED"
    elif escalations:
        readiness = "ESCALATE"
    elif missing_docs:
        readiness = "GAPS_FOUND"
    else:
        readiness = "READY_TO_DRAFT"

    audit_blob = json.dumps({
        "v": RULEBOOK_VERSION, "name": profile.business_name,
        "pathway": pathway, "readiness": readiness,
        "findings": [f.rule_id + ":" + f.status.value for f in findings],
    }, sort_keys=True)

    return DecisionPack(
        rulebook_version=RULEBOOK_VERSION,
        business_name=profile.business_name,
        pathway=pathway,
        readiness_state=readiness,
        applicable_threshold_inr=threshold,
        threshold_utilisation_pct=util_pct,
        trigger_proximity_warning=proximity_warn,
        missing_facts=missing_facts,
        findings=findings,
        premises_chain=premises_chain,
        missing_documents=missing_docs,
        verification_track=ver_track,
        escalations=escalations,
        refusals=refusals,
        disclaimer=disclaimer,
        audit_hash=hashlib.sha256(audit_blob.encode()).hexdigest()[:12],
    )


def diff_decisions(before: DecisionPack, after: DecisionPack) -> Dict[str, object]:
    """Counterfactual Pathway Diff between two versions of the same MSME profile."""
    b_map = {f.rule_id: f.status.value for f in before.findings}
    a_map = {f.rule_id: f.status.value for f in after.findings}
    rule_changes = {}
    for rid in sorted(set(b_map) | set(a_map)):
        if b_map.get(rid) != a_map.get(rid):
            rule_changes[rid] = f"{b_map.get(rid, 'N/A')} -> {a_map.get(rid, 'N/A')}"
    return {
        "pathway_changed": before.pathway != after.pathway,
        "pathway_before": before.pathway,
        "pathway_after": after.pathway,
        "threshold_change": f"₹{before.applicable_threshold_inr:,} -> ₹{after.applicable_threshold_inr:,}"
        if before.applicable_threshold_inr != after.applicable_threshold_inr else "Unchanged",
        "rule_status_diffs": rule_changes,
        "readiness_diff": f"{before.readiness_state} -> {after.readiness_state}",
    }


if __name__ == "__main__":
    # Live Demo Trace: Sunita's Achaar Ghar (Indore, MP) v1 -> v2 -> v3
    sunita_v1 = BusinessProfile(
        business_name="Sunita's Achaar Ghar",
        state="Madhya Pradesh", constitution="proprietorship",
        supply_type="goods_only", annual_turnover_inr=1_400_000,
        interstate_supply=False, sells_via_eco=True,
        premises=PremisesEvidence(
            possession_type="family_consent",
            bill_holder_name="Ramesh Verma",
            applicant_pan_name="Sunita Verma",
            has_utility_bill=True, utility_bill_age_months=1.0,
            has_noc_consent_letter=False, has_owner_id_proof=False,
            bill_address_text="Plot 14 Scheme 54 Vijay Nagar Indore 452010",
            reg01_address_text="Vijay Nagar Indore 452010",
        ),
    )
    sunita_v2 = BusinessProfile(**{
        **asdict(sunita_v1),
        "interstate_supply": True,
        "wants_composition": True,
        "est_monthly_b2b_output_tax_inr": 45_000,
        "premises": sunita_v1.premises,
    })
    sunita_v3 = BusinessProfile(**{
        **asdict(sunita_v2),
        "supply_type": "mixed",
        "ambiguous_side_income": True,
        "premises": sunita_v1.premises,
    })

    d1, d2, d3 = evaluate_profile(sunita_v1), evaluate_profile(sunita_v2), evaluate_profile(sunita_v3)
    print("=== V1 (Intra-state ECO) ===")
    print(f"Pathway: {d1.pathway}\nProximity: {d1.trigger_proximity_warning}")
    print(f"Premises gaps: {d1.missing_documents}\nAudit: {d1.audit_hash}\n")
    print("=== DIFF V1 -> V2 (Adds Jaipur shipping + asks for Composition + B2B tax ₹45k/mo) ===")
    print(json.dumps(diff_decisions(d1, d2), indent=2, ensure_ascii=False))
    print("\n=== DIFF V2 -> V3 (Adds sporadic paid/free cooking classes) ===")
    print(json.dumps(diff_decisions(d2, d3), indent=2, ensure_ascii=False))
