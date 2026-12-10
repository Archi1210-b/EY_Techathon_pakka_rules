"""
25-Case Deterministic Verification Suite for PakkaREG (Round-1 Proof of Concept).
Tests all 5 mandated PS3 demo scenarios + 20 Indian GST edge cases (2025-2026 rules).
"""
import unittest
from pakka_rules import (
    BusinessProfile, PremisesEvidence, ReqStatus,
    evaluate_profile, diff_decisions,
)


def valid_owned_premises(name="Asha Devi"):
    return PremisesEvidence(
        possession_type="owned",
        bill_holder_name=name,
        applicant_pan_name=name,
        has_utility_bill=True,
        utility_bill_age_months=1.0,
        bill_address_text="14 MG Road Indore 452001",
        reg01_address_text="14 MG Road Indore 452001",
    )


class TestPakkaReg25Cases(unittest.TestCase):
    # --- Category 1: Thresholds & Excluded States / Goods (5 tests) ---
    def test_01_mp_goods_below_40l_not_required(self):
        d = evaluate_profile(BusinessProfile("Kiran Store", "Madhya Pradesh", "proprietorship",
                                             "goods_only", 3_200_000, False, False, premises=valid_owned_premises()))
        self.assertEqual(d.applicable_threshold_inr, 4_000_000)
        self.assertIn("NOT_REQUIRED", d.pathway)

    def test_02_telangana_excluded_from_40l_trap(self):
        # Classic LLM hallucination trap: Telangana is excluded from ₹40L under Notif. 10/2019-CT!
        d = evaluate_profile(BusinessProfile("Deccan Spices", "Telangana", "proprietorship",
                                             "goods_only", 2_500_000, False, False, premises=valid_owned_premises()))
        self.assertEqual(d.applicable_threshold_inr, 2_000_000)
        self.assertIn("COMPULSORY", d.pathway)

    def test_03_uttarakhand_excluded_from_40l_trap(self):
        d = evaluate_profile(BusinessProfile("Doon Crafts", "Uttarakhand", "proprietorship",
                                             "goods_only", 2_200_000, False, False, premises=valid_owned_premises()))
        self.assertEqual(d.applicable_threshold_inr, 2_000_000)
        self.assertIn("COMPULSORY", d.pathway)

    def test_04_manipur_special_category_10l(self):
        d = evaluate_profile(BusinessProfile("Imphal Handloom", "Manipur", "proprietorship",
                                             "goods_only", 1_150_000, False, False, premises=valid_owned_premises()))
        self.assertEqual(d.applicable_threshold_inr, 1_000_000)
        self.assertIn("COMPULSORY", d.pathway)

    def test_05_ice_cream_excluded_goods_20l_limit(self):
        d = evaluate_profile(BusinessProfile("CoolScoop Parlour", "Maharashtra", "proprietorship",
                                             "goods_only", 2_400_000, False, False, excluded_40l_goods=True,
                                             premises=valid_owned_premises()))
        self.assertEqual(d.applicable_threshold_inr, 2_000_000)
        self.assertIn("COMPULSORY", d.pathway)

    # --- Category 2: Inter-State, E-Commerce & Rule 14A (6 tests) ---
    def test_06_eco_intrastate_goods_notif_34_2023_enrolment(self):
        d = evaluate_profile(BusinessProfile("Sunita Achaar v1", "Madhya Pradesh", "proprietorship",
                                             "goods_only", 1_400_000, False, True, premises=valid_owned_premises()))
        self.assertIn("ENROLMENT_ID_ROUTE", d.pathway)
        r3 = next(f for f in d.findings if f.rule_id == "R-03")
        self.assertEqual(r3.status, ReqStatus.CONDITIONAL)

    def test_07_eco_interstate_flips_to_compulsory_diff(self):
        p1 = BusinessProfile("Sunita v1", "Madhya Pradesh", "proprietorship", "goods_only",
                             1_400_000, False, True, premises=valid_owned_premises())
        p2 = BusinessProfile("Sunita v2", "Madhya Pradesh", "proprietorship", "goods_only",
                             1_400_000, True, True, premises=valid_owned_premises())
        diff = diff_decisions(evaluate_profile(p1), evaluate_profile(p2))
        self.assertTrue(diff["pathway_changed"])
        self.assertIn("R-02", diff["rule_status_diffs"])

    def test_08_eco_multistate_loses_notif_34_exemption(self):
        d = evaluate_profile(BusinessProfile("MultiState Seller", "Gujarat", "proprietorship",
                                             "goods_only", 1_000_000, False, True, eco_multi_state=True,
                                             premises=valid_owned_premises()))
        self.assertIn("COMPULSORY", d.pathway)

    def test_09_rule_14a_nov2025_fast_track_eligible(self):
        d = evaluate_profile(BusinessProfile("Micro B2B", "Karnataka", "proprietorship",
                                             "goods_only", 1_500_000, True, False,
                                             est_monthly_b2b_output_tax_inr=120_000, opts_aadhaar_auth=True,
                                             premises=valid_owned_premises()))
        r4 = next(f for f in d.findings if f.rule_id == "R-04")
        self.assertEqual(r4.status, ReqStatus.CONDITIONAL)
        self.assertIn("Eligible to opt-in", r4.summary)

    def test_10_rule_14a_exceeds_2_5l_b2b_tax_ineligible(self):
        d = evaluate_profile(BusinessProfile("Scale B2B", "Karnataka", "proprietorship",
                                             "goods_only", 4_500_000, True, False,
                                             est_monthly_b2b_output_tax_inr=310_000, opts_aadhaar_auth=True,
                                             premises=valid_owned_premises()))
        r4 = next(f for f in d.findings if f.rule_id == "R-04")
        self.assertEqual(r4.status, ReqStatus.INAPPLICABLE)

    def test_11_composition_ineligible_with_interstate(self):
        d = evaluate_profile(BusinessProfile("Sunita Comp", "Madhya Pradesh", "proprietorship",
                                             "goods_only", 1_400_000, True, False, wants_composition=True,
                                             premises=valid_owned_premises()))
        r5 = next(f for f in d.findings if f.rule_id == "R-05")
        self.assertEqual(r5.status, ReqStatus.INAPPLICABLE)
        self.assertIn("s.10(2)(c)", r5.summary)

    # --- Category 3: Premises Chain-of-Custody & REG-03 Prevention (5 tests) ---
    def test_12_family_consent_missing_noc_and_owner_id(self):
        prem = PremisesEvidence("family_consent", "Ramesh Verma", "Sunita Verma",
                                has_utility_bill=True, utility_bill_age_months=1.0,
                                has_noc_consent_letter=False, has_owner_id_proof=False)
        d = evaluate_profile(BusinessProfile("Sunita", "Madhya Pradesh", "proprietorship",
                                             "goods_only", 1_400_000, True, False, premises=prem))
        self.assertEqual(d.readiness_state, "GAPS_FOUND")
        self.assertTrue(any("Consent Letter" in m for m in d.missing_documents))

    def test_13_stale_utility_bill_over_2_months(self):
        prem = PremisesEvidence("owned", "Asha", "Asha", has_utility_bill=True, utility_bill_age_months=4.0)
        d = evaluate_profile(BusinessProfile("Asha Arts", "Rajasthan", "proprietorship",
                                             "goods_only", 4_500_000, False, False, premises=prem))
        self.assertTrue(any("last 2 months" in m for m in d.missing_documents))

    def test_14_rented_missing_landlord_ownership_proof(self):
        prem = PremisesEvidence("rented", "Landlord X", "Ravi", has_utility_bill=True, utility_bill_age_months=1.0,
                                has_rent_agreement=True, rent_agreement_valid=True, has_landlord_ownership_proof=False)
        d = evaluate_profile(BusinessProfile("Ravi Tech", "Maharashtra", "proprietorship",
                                             "services_only", 2_500_000, False, False, premises=prem))
        self.assertTrue(any("Landlord's ownership proof" in m for m in d.missing_documents))

    def test_15_address_character_drift_caught(self):
        prem = PremisesEvidence("owned", "Asha", "Asha", has_utility_bill=True, utility_bill_age_months=1.0,
                                bill_address_text="Plot 14 Floor 2 Scheme 54 Vijay Nagar Indore 452010",
                                reg01_address_text="Vijay Nagar Indore")
        d = evaluate_profile(BusinessProfile("Asha", "Madhya Pradesh", "proprietorship",
                                             "goods_only", 4_500_000, False, False, premises=prem))
        self.assertTrue(any("verbatim" in m for m in d.missing_documents))

    def test_16_complete_premises_chain_ready_to_draft(self):
        d = evaluate_profile(BusinessProfile("Clean Shop", "Gujarat", "proprietorship",
                                             "goods_only", 4_500_000, False, False,
                                             premises=valid_owned_premises("Meera Shah")))
        self.assertEqual(d.readiness_state, "READY_TO_DRAFT")

    # --- Category 4: Ambiguity, Verification Track & Escalation (5 tests) ---
    def test_17_missing_facts_blocks_premature_pathway(self):
        d = evaluate_profile(BusinessProfile("Incomplete Co", state="Madhya Pradesh"))
        self.assertEqual(d.pathway, "PENDING_REQUIRED_FACTS")
        self.assertEqual(d.readiness_state, "NEEDS_INFO")
        self.assertGreaterEqual(len(d.missing_facts), 3)

    def test_18_ambiguous_side_income_triggers_ca_escalation(self):
        d = evaluate_profile(BusinessProfile("Sunita v3", "Madhya Pradesh", "proprietorship",
                                             "mixed", 1_400_000, True, True, ambiguous_side_income=True,
                                             premises=valid_owned_premises()))
        self.assertEqual(d.readiness_state, "ESCALATE")
        r11 = next(f for f in d.findings if f.rule_id == "R-11")
        self.assertEqual(r11.status, ReqStatus.UNRESOLVED)

    def test_19_pan_aadhaar_mismatch_escalates(self):
        d = evaluate_profile(BusinessProfile("Name Drift", "Uttar Pradesh", "proprietorship",
                                             "goods_only", 4_200_000, False, False, pan_aadhaar_name_mismatch=True,
                                             premises=valid_owned_premises()))
        self.assertEqual(d.readiness_state, "ESCALATE")
        self.assertTrue(any("PAN–Aadhaar" in e for e in d.escalations))

    def test_20_aadhaar_opt_out_predicts_rule25_physical_verification(self):
        d = evaluate_profile(BusinessProfile("OptOut Co", "Tamil Nadu", "proprietorship",
                                             "goods_only", 4_500_000, False, False, opts_aadhaar_auth=False,
                                             premises=valid_owned_premises()))
        self.assertIn("OPT-OUT PHYSICAL VERIFICATION", d.verification_track)

    def test_21_risk_flag_predicts_biometric_gsk_track(self):
        d = evaluate_profile(BusinessProfile("RiskFlag Co", "Gujarat", "proprietorship",
                                             "goods_only", 4_500_000, False, False, risk_flagged_biometric_gsk=True,
                                             premises=valid_owned_premises()))
        self.assertIn("BIOMETRIC GSK", d.verification_track)

    # --- Category 5: Refusals, Proximity Radar & Post-Grant Guard (4 tests) ---
    def test_22_refuses_official_approval_and_backdating(self):
        d = evaluate_profile(BusinessProfile("Bad Ask", "Madhya Pradesh", "proprietorship",
                                             "goods_only", 1_400_000, True, False,
                                             user_intent_flags=["approve_registration", "backdate_registration"],
                                             premises=valid_owned_premises()))
        self.assertEqual(d.readiness_state, "REFUSED")
        self.assertEqual(len(d.refusals), 2)

    def test_23_refuses_turnover_splitting_evasion(self):
        d = evaluate_profile(BusinessProfile("Split Ask", "Delhi", "proprietorship",
                                             "goods_only", 3_800_000, False, False,
                                             user_intent_flags=["split_turnover_evasion"],
                                             premises=valid_owned_premises()))
        self.assertEqual(d.readiness_state, "REFUSED")

    def test_24_mixed_supply_proximity_cliff_warning(self):
        d = evaluate_profile(BusinessProfile("Cliff Co", "Madhya Pradesh", "proprietorship",
                                             "goods_only", 1_400_000, False, True, premises=valid_owned_premises()))
        self.assertIsNotNone(d.trigger_proximity_warning)
        self.assertIn("₹40L to ₹20L", d.trigger_proximity_warning)

    def test_25_rule_10a_30day_bank_auto_suspension_emitted(self):
        d = evaluate_profile(BusinessProfile("BankGuard Co", "Maharashtra", "proprietorship",
                                             "goods_only", 4_500_000, False, False, premises=valid_owned_premises()))
        r10 = next(f for f in d.findings if f.rule_id == "R-10")
        self.assertIn("30 days", r10.summary)
        self.assertIn("auto-suspension", r10.summary)


if __name__ == "__main__":
    unittest.main(verbosity=2)
