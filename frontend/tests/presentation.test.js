import { test } from "node:test";
import assert from "node:assert/strict";
import { validateUser } from "../src/context/authSession.js";
import { riskTitle, riskOutcome, riskReason, readerRiskGap, readerRiskLine } from "../src/utils/riskPresentation.js";

test("only active supported account profiles are accepted", () => {
  for (const role of ["user", "admin"]) {
    const profile = {user_id: "account", role, is_active: true};
    assert.equal(validateUser(profile), profile);
  }
  for (const profile of [null, {}, {user_id: "account", role: "admin"}, {user_id: "account", role: "admin", is_active: false}, {user_id: "account", role: "reviewer", is_active: true}]) {
    assert.throws(() => validateUser(profile), /not authorized/);
  }
});
test("risk labels hide internal IDs without changing outcome meaning", () => {
  assert.equal(riskTitle("RK-001 — Long payment period"), "Time allowed for payment");
  assert.equal(riskOutcome("unassessed"), "Not enough information");
  assert.equal(riskOutcome("not_triggered"), "No issue found in this check");
  assert.equal(riskOutcome("__proto__"), "Outcome unavailable");
  assert.equal(riskReason(""), "No explanation is available for this check.");
  assert.equal(readerRiskGap("Risk rule RK-001 (Long payment period): Evidence missing"), "Risk check: Time allowed for payment — Evidence missing");
  assert.equal(readerRiskLine("HIGH risk: Long payment period. Review terms."), "High risk: Time allowed for payment. Review terms.");
});
