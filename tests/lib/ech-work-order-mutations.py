"""Broken product variants, each judged at its designated public control."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]
BODY = ROOT / "tests/lib/ech-work-order.test.py"
AUTH = "skills/lcars-eeh/work-order.py"
ECH = "skills/lcars-eeh/ech.sh"
RUN = "skills/lcars-run/run.sh"
FEEDBACK = "skills/lcars-feedback/feedback.sh"


def mutations():
    variants = [
        ("omit landing binding", ECH,
         '  lcars_ech_bind_order "$MISSIONS/$m" || return 1', "  :",
         ("test_existing_scoped_mission_binds_at_land_and_merges",)),
        ("escalate outside scope", AUTH,
         "if unit in scope:", "if True:",
         ("test_c01b_escalation_is_refused_before_spending_attention",)),
        ("resurrect answered pending mirror", ECH,
         "if not answered:", "if True:",
         ("test_ech_consumes_stale_pending_mirror_of_answered_question",)),
        ("ignore saved gate answers", "skills/lcars-respond/recorded-answer.py",
         'records = saved.get("answers", [saved])', "records = []",
         ("test_driver_consumes_recorded_answer_instead_of_asking_again",)),
        ("reuse a consumed answer", "skills/lcars-respond/recorded-answer.py",
         'if state.get("consumedAnswer") == fingerprint:', "if False:",
         ("test_recorded_answer_is_not_consumed_twice_or_for_another_ticket",)),
        ("false Done after a failed merge", "skills/lcars-approve/approve.sh",
         'if [ "$merged_ok" -ne 1 ]; then', "if false; then",
         ("test_failed_merge_leaves_existing_mission_at_verify_never_done",)),
        ("inherit merge permission in a new order", AUTH,
         'if order.get("merge_policy") not in ("merge", "wait"):',
         'order.setdefault("merge_policy", "merge")\n'
         '    if order.get("merge_policy") not in ("merge", "wait"):',
         ("test_new_order_without_merge_policy_refuses_instead_of_inheriting",)),
        ("anonymous identity returns success", "skills/lcars-eeh/work-order.sh",
         '''  if [ -z "$caller" ]; then
    "${LCARS_PYTHON_BIN:-python3}" "$LCARS_WORK_ORDER_DIR/work-order.py" anonymous "$2"
    return $?
  fi''',
         '  [ -n "$caller" ] || return 0',
         ("test_anonymous_work_order_normal_approve_refuses_before_mutation",
          "test_anonymous_work_order_reapprove_refuses_before_mutation",
          "test_anonymous_work_order_inbox_approve_refuses_before_mutation",
          "test_anonymous_work_order_web_dispatch_refuses_before_mutation")),
        ("ignore merge_policy", AUTH, 'policy = order["merge_policy"]', "policy = None",
         ("test_merge_permission_lands_without_a_human",
          "test_wait_permission_stops_with_open_pr_and_no_merge")),
        ("bypass direct caller guard", "skills/lcars-approve/approve.sh",
         'lcars_ech_authorize approve "$MISSION_DIR" || exit 1', ":",
         ("test_direct_approval_cannot_bypass_wait_or_claim_an_unknown_seat",)),
        ("drop ECH identity at gate", ECH, 'export LCARS_ECH_CALLER="${ECH_AS:-main}"',
         "unset LCARS_ECH_CALLER",
         ("test_in_work_gate_is_answered_and_resumes_without_a_human",)),
        ("policy bypasses the work order", ECH,
         'if [ -n "$mission" ] && [ "$action" != send-back ]; then', "if false; then",
         ("test_factory_policy_uses_the_jobs_merge_permission",)),
        ("send back to Align", FEEDBACK, 'set_stage "research"', 'set_stage "align"',
         ("test_send_back_enters_research_and_advances_with_feedback",)),
        ("omit feedback from Research input", FEEDBACK,
         '} >>"$MISSION_DIR/prd.md"', '} >/dev/null',
         ("test_send_back_enters_research_and_advances_with_feedback",)),
        ("stale base only warns", RUN,
         'if [ "${LCARS_BASE_VERDICT:-}" = stale ]; then', "if false; then",
         ("test_stale_base_blocks_before_any_stage_worker",)),
        ("fresh base also blocks", RUN,
         'if [ "${LCARS_BASE_VERDICT:-}" = stale ]; then', "if true; then",
         ("test_fresh_base_does_not_block_the_stage",)),
        ("direct stage bypasses freshness", RUN,
         '${LCARS_STAGE_BASE_CHECKED:-0}', '${LCARS_STAGE_BASE_CHECKED:-1}',
         ("test_direct_stage_cannot_bypass_the_stale_base_block",)),
        ("freshness gate cannot clear", RUN,
         'escalationType)" = freshness ]; then',
         'escalationType)" = unused-freshness ]; then',
         ("test_fixing_the_base_clears_only_its_gate_and_advances",)),
        ("merge despite red checks", "skills/lcars-approve/approve.sh",
         'host pr-checks "${MERGE_ARGS[@]}"', ":",
         ("test_failing_or_pending_checks_block_ech_merge",)),
        ("reuse another job's permission", AUTH,
         'if not path.exists() or read(path) != order:', "if not path.exists():",
         ("test_new_job_cannot_inherit_the_previous_jobs_permission",)),
        ("borrow permission outside this job", AUTH,
         'if not in_mission_tree(mission, roots):', 'if False:',
         ("test_an_unrelated_mission_cannot_borrow_the_active_jobs_permission",)),
        ("deny this job's logged child", AUTH,
         "return current in roots", "return mission.name in roots",
         ("test_an_unrelated_mission_cannot_borrow_the_active_jobs_permission",)),
        ("reuse a completed job's permission", AUTH,
         'if order.get("endedAt"):', "if False:",
         ("test_finished_work_order_cannot_authorise_later_work",)),
        ("do not bind the order", AUTH, 'with path.open("x") as handle:',
         "return\n    with path.open(\"x\") as handle:",
         ("test_factory_admits_and_binds_only_the_explicit_work_order",)),
        ("allow self granting", ECH, "workOrder|workOrder.*)", "unused-work-order-key)",
         ("test_permission_cannot_be_self_granted_with_record",)),
        ("require a second reapprove grant", ECH,
         'if [ -n "$order_id" ]; then', "if false; then",
         ("test_job_permission_covers_green_reapproval_without_a_second_question",)),
        ("omit job-scoped prompt and record", "skills/lcars-brief/brief.sh",
         "this work order only", "standing permission",
         ("test_permission_is_explicit_and_job_scoped_not_a_standing_default",)),
    ]
    for kind in ("money", "public", "scope"):
        variants.append((
            "allow " + kind, AUTH,
            '("money", "spend", "public", "scope", "permission")',
            repr(tuple(x for x in ("money", "spend", "public", "scope", "permission")
                       if x != kind)),
            ("test_money_public_and_spec_deviation_still_stop_with_merge_permission",),
        ))
    count = 0
    started = time.monotonic()
    Path(os.environ["TMPDIR"]).mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=os.environ["TMPDIR"], prefix="mutations-") as tmp:
        product = Path(tmp).resolve() / "product"
        shutil.copytree(ROOT / "skills", product / "skills")
        for label, path, old, new, controls in variants:
            target = product / path
            original = (ROOT / path).read_text()
            if old not in original:
                raise AssertionError("mutation anchor missing: " + label)
            target.write_text(original.replace(old, new))
            try:
                for control in controls:
                    tick = time.monotonic()
                    result = subprocess.run(
                        [sys.executable, str(BODY), "WorkOrder." + control],
                        env=dict(os.environ, LCARS_AUTH_PRODUCT=str(product)),
                        stdin=subprocess.DEVNULL, text=True,
                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=60)
                    if result.returncode == 0 or ("FAIL: " + control) not in result.stdout:
                        print(result.stdout)
                        raise AssertionError("mutation survived or was inconclusive: " +
                                             label + " / " + control)
                    count += 1
                    print(f"CAUGHT {label} -> {control}; ELAPSED {time.monotonic() - tick:.1f}s")
            finally:
                target.write_text(original)
    print(f"MUTATIONS: {len(variants)} variants, {count} control kills; "
          f"ELAPSED {time.monotonic() - started:.1f}s")


if __name__ == "__main__":
    mutations()
