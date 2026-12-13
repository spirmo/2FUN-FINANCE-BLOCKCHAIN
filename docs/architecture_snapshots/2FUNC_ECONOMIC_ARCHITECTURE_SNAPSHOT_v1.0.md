# 2FUNC Economic Architecture Snapshot v1.0

## 2FUN / توفان
## Unified Value, Points, Settlement and Token Economics

- Document: 2FUNC Economic Architecture Snapshot
- Version: 1.0
- Status: Architecture Snapshot
- Purpose: Establish the economic design decisions and implementation boundaries
- Primary Asset: 2FUNC
- Calculation Engine: UVI
- Reference Value Unit: Drik (دریک)
- Ecosystem: 2FUN
- Scope: POINT, SHIR, ΣSHIR, 2FUNC, Drik, Drika, reward valuation, settlement, issuance and economic history

---

# 1. Purpose and Scope

This document records the economic architecture decisions established for 2FUN and 2FUNC.

It defines the relationships between activity points, progression, value-based rewards, settlement, the six principal units, and the eventual blockchain asset.

This snapshot is the reference for subsequent implementation planning.

It does not, by itself, authorize deployment, minting, token issuance, or changes to an existing smart contract.

Any formulas or policies not yet formally approved must remain explicitly unresolved until a formal decision is recorded.

## 1.1 Core Architecture Principles

1. POINT is the base activity and progression score.
2. The value-based reward amount is distinct from the base score.
3. POINT is not a directly spendable economic asset.
4. Economic assets are used for eligible in-ecosystem expenditures.
5. UVI calculates value-based rewards and settlement amounts.
6. Settlement must not erase a user's historical base-point progression.
7. A valid activity must be validated before points are awarded.
8. Proven fraud requires a recorded correction of the affected base and value-based rewards.
9. Every settlement must be traceable and protected against duplicate execution.
10. 2FUNC issuance must comply with the supply cap and the applicable issuance policy.
11. The central EventBus communicates events between system components.
12. Historical records must be preserved. Follow the principle:
    **Archive, Never Delete.**

---

# 2. The Six Principal Units

The economic architecture recognizes six principal units.

| No. | Unit | Persian Name | Principal Role |
|---|---|---|---|
| 1 | POINT | پوینت | Base activity score and progression |
| 2 | SHIR | شیر | Intermediate value-computation unit |
| 3 | ΣSHIR | تن شیر | Intermediate value-computation unit |
| 4 | 2FUNC | توفان سی | Principal intended blockchain coin |
| 5 | Drik | دریک | Reference value unit |
| 6 | Drika | دریکا | Value asset and automatic settlement destination |

The exact economic and technical interfaces between all six units must be implemented through consistent central rules rather than duplicated conversion formulas across independent modules.

POINT is a score, not one of the spendable economic assets.

The five value assets available for in-ecosystem economic use are:

- Drika
- SHIR
- ΣSHIR
- 2FUNC
- Drik

2FUNC is the principal intended blockchain coin. SHIR, ΣSHIR, Drik and Drika must retain their defined roles and must not be silently treated as interchangeable with POINT.

The implementation must not invent additional conversion guarantees beyond the ratios and rules explicitly established in this document or subsequently approved.

---

# 3. POINT Semantics

## 3.1 Canonical Meaning

Whenever POINT is mentioned in 2FUN economic discussions, the default meaning is:

**Base POINT — امتیاز پایه**

Unless explicitly qualified, POINT means base points, not value points, settlement units, or a blockchain token.

## 3.2 Base Points

Technical field:

`base_points`

Purpose:

- Measure valid user activity.
- Determine progression and level eligibility.
- Support rank and colony-position rules where base points are the specified criterion.
- Preserve the historical value of a user's valid activities.

Base points must not decrease merely because the value of 2FUNC increases.

Spending or settling an economic asset must not erase the user's historical base-point achievement.

If a rank requires a cumulative threshold of valid base points, the system must evaluate that threshold according to the rank's explicit rules.

A governance position must not, by itself, grant unrestricted authority to mint 2FUNC.

## 3.3 Value Points

Technical field:

`value_points`

Meaning:

The value-based reward amount calculated from an eligible activity's base reward and the applicable 2FUNC value index and UVI policy.

Purpose:

- Reflect the value-based reward calculation.
- Determine the amount eligible for the settlement calculation.
- Prevent historical base-point progression from being confused with economic reward value.

Value points are not the user's base points and must not replace the base-point history.

The approved value-based reward formula is recorded in Section 4.2 and must not alter the historical `base_points` record.

## 3.4 Settlement Units

Concept:

Independent settlement amount calculated by UVI from value points.

A settlement amount is not a new base-point achievement.

The settlement result must not modify the historical `base_points` earned by a user.

A settlement operation must consume or close the corresponding eligible settlement entitlement so that it cannot be settled twice.

The approved computational settlement relationship is four eligible `value_points` to one Drika, with remainders below four carried forward. Remaining implementation decisions are limited to technical field names, precision and state handling; they must preserve this approved relationship.

---

# 4. Base Reward and Value-Based Reward

## 4.1 Fixed Base Reward for an Activity

The base reward for the same activity under the same reward-rule version remains fixed.

A change in the 2FUNC value index must not silently rewrite the activity's base reward or historical base-point progression.

Changes to reward rules must be versioned, and every activity must retain its applicable reward-rule version.

## 4.2 Approved Value-Based Reward Formula

The approved formula is:

`AdjustedReward = BaseReward * (ReferencePrice / CurrentPrice)`

This formula determines the value-based reward amount expressed in `value_points`.

- `BaseReward` is the fixed base reward defined by the applicable activity reward rule.
- `ReferencePrice` is the approved reference index used by the applicable reward policy.
- `CurrentPrice` is the current valid index observation used for that calculation.
- `AdjustedReward` is the resulting value-based reward amount.

The formula does not change the user's base POINT history or the original BaseReward.

The reference and current observations must use the approved index policy, including source, observation time and validity rules. Calculations must preserve the required numeric precision and must not introduce undocumented intermediate rounding.

The confidential internal base price must never be exposed through public user interfaces, public APIs, public reports or user-facing reward explanations.

## 4.3 Transparent Calculation Records

For every applicable activity and reward calculation, preserve:

- Unique activity/event identifier and user identifier.
- Activity type and timestamp.
- Applicable reward-rule version.
- Base reward in POINT.
- Reference index value, source and observation time.
- Current index value, source and observation time.
- Calculated `value_points`.
- Applicable UVI policy version.
- Calculation precision and relevant inputs.
- Settlement eligibility, status and settlement reference, where applicable.

Historical calculations must remain explainable. A later index observation must not silently rewrite a previously recorded calculation.

The term `value_points` identifies the value-based reward amount and must not be presented as a deduction from the user's base score.

# 5. Activity Validation and Proven Fraud

## 5.1 Invalid Activities

A valid activity must be established before points are awarded.

Activities that fail the required validity rules receive no points.

## 5.2 Proven Fraud and Recovery
When fraud is confirmed:
- Fraudulent rewards not yet transferred to the user wallet must be reversed, and the applicable penalty must be imposed.
- If a fraudulent reward has been transferred to the user wallet or spent, all ecosystem assets held by the user must be blocked pending final determination.
- If the violation is proven and approved by the governance team, the original violation amount, applicable penalty and assessed damages must be allocated from the blocked assets.
- Only the remaining excess balance may be released after the approved obligations have been allocated.
- If blocked assets are insufficient, the outstanding balance must be recorded, and a portion of eligible future rewards and ecosystem assets must be allocated toward the outstanding principal, penalties and damages until the debt is fully settled.
- Allocation from future rewards and assets must follow separately approved governance rules.
- Reversal transactions must have unique identifiers, be idempotent and be linked to the original transaction where applicable.
- Original transactions and historical records must never be deleted or overwritten.
- Every allocation, repayment and release must be recorded as a new permanent ledger event.
- Confiscation of blocked assets for the benefit of the ecosystem requires governing-board approval.

The exact penalty and damages formula, allocation rates, applicable deadlines and detailed adjudication procedure must follow separately approved governance rules; this snapshot does not invent numerical rates or formulas.

Every correction, reversal, penalty, damages assessment, asset allocation, repayment, release or confiscation must be recorded as a new permanent ledger event.

No recovery operation may silently bypass accounting integrity, transaction history or the 2FUNC supply cap.
# 6. Point-to-Value Ratios

The following relationships are the approved computational reference ratios.

## 6.1 Drika and POINT

**4 eligible value_points = 1 Drika**

For daily value-reward settlement, every four eligible `value_points` correspond computationally to one Drika.

POINT remains an activity and progression score, not a spendable or transferable asset.

The conversion relationship does not make base POINT itself an economic asset and does not authorize settlement of ineligible base-point history.

A remainder smaller than four POINT must be carried forward and added to the next eligible day's value-point amount. It must never be silently discarded.

Settlement must not reduce or erase historical `base_points`.

## 6.2 SHIR and ΣSHIR

The approved relationships are:

- 1 SHIR = 250 Drika = 1,000 POINT.
- 1 ΣSHIR = 10 SHIR = 2,500 Drika = 10,000 POINT.

## 6.3 2FUNC

The approved computational relationships are:

- 1 2FUNC = 2 ΣSHIR.
- 1 2FUNC = 5,000 Drika.
- 1 2FUNC = 20,000 POINT under the established computational reference.

These ratios describe the approved unit relationships. They do not make POINT spendable or independently authorize on-chain issuance.

## 6.4 Drik

**1 Drik = 2,000,000 2FUNC**

This is the established reference ratio.

All conversion and settlement operations must use the central approved conversion rules and preserve precision and remainder requirements.

## 6.5 Conversion and Accounting Boundaries

Drika is simultaneously the value asset, the default settlement destination and the base unit of the central value ledger.

All principal value-unit amounts must be computable and recordable in Drika.

The total Drika supply relationship must remain consistent with the total 2FUNC supply and the approved Drika-to-2FUNC ratio.

Reference ratios do not independently authorize minting, redemption or supply-cap exceptions.

# 7. Daily Settlement Window

## 7.1 User Selection and Settlement Window

The approved daily user window is:

- Opens: 22:30.
- Closes: 23:30.
- Automatic settlement fallback: 23:30–24:00.

The production time-zone identifier must be explicitly configured and used consistently by the backend, user interface, scheduled jobs and settlement records. Device-local time must not implicitly determine the settlement deadline.

## 7.2 User-Selectable Destinations

The user may select any of the following five settlement destinations:

1. Drika.
2. SHIR.
3. ΣSHIR.
4. 2FUNC.
5. Drik.

The system must support both:

- Saving a valid destination preference for subsequent days until the user changes it.
- Selecting a destination manually for an individual day.

If no valid destination is available for the applicable settlement, the default destination is Drika.

The selected destination and its applicable conversion policy must be recorded.

## 7.3 Automatic Settlement

If the user has not completed a valid settlement during the 22:30–23:30 window, the system automatically settles the eligible outstanding amount to Drika during 23:30–24:00.

The automatic process must:

- Identify eligible outstanding settlement entitlements.
- Exclude amounts already successfully settled.
- Exclude portions currently being processed under a valid request.
- Apply the approved Drika settlement rule.
- Record the resulting amount and settlement reference.
- Preserve base-point history and value-point remainders.
- Prevent duplicate execution.

## 7.4 Settlement Identity and Idempotency

Each daily settlement must have a unique identifier.

Where applicable, each settlement portion, execution attempt and user-requested retry cycle must have its own identifier linked to the parent daily settlement.

Repeated requests, application restarts, network disconnections or scheduler re-execution must not cause a successfully settled portion to execute again.

## 7.5 Partial Failure and Retry Policy

If a settlement contains successful and unsuccessful portions, successful portions must remain completed. Only unsuccessful portions may be retried.

If a transfer may have completed but its confirmation response was not received, the portion must enter `UNKNOWN`.

For an `UNKNOWN` portion:

- Inspect the authoritative ledger and transaction identifier.
- Reconcile the actual transfer outcome.
- Do not retry until the outcome has been determined.

Each settlement cycle permits at most 10 automatic attempts.

After 10 unsuccessful automatic attempts, the remaining portion stays `PENDING` until the user explicitly requests another retry.

Each user retry request starts a new retry cycle with up to 10 automatic attempts. The process may continue through new user-requested cycles until settlement is complete.

If three user-requested retry cycles have occurred without full completion, the issue must be reported to support.

Every attempt and state transition must be traceable. No successful portion may be repeated during recovery.

# 8. POINT Is Not Spendable

POINT is an activity and progression score.

POINT is not directly spendable for goods, services or other in-ecosystem expenditures.

The value assets used for eligible ecosystem expenses are:

- Drika
- SHIR
- ΣSHIR
- 2FUNC
- Drik

The economic flow is:

`Valid Activity`
    -> `Base POINT`
    -> `Value-Based Reward Calculation`
    -> `UVI Settlement Calculation`
    -> `Eligible Value Asset`
    -> `In-Ecosystem Expenditure`

The user's base-point progression must not be reduced simply because an eligible value asset is spent.

The following concepts must remain separate:

- Lifetime base points earned.
- Historical corrections to base points.
- Value points calculated.
- Outstanding settlement entitlement.
- Settlement already completed.
- Current balances of value assets.
- 2FUNC allocated but not yet issued.
- 2FUNC actually issued on-chain.

An asset balance and a historical activity score are different accounting concepts.

## 8.1 Example

A user may have:

- 150,000,000 lifetime base POINT earned.
- 110,000,000 POINT-equivalent historical expenditure or settlement activity, if such an accounting metric is explicitly maintained.
- 40,000,000 current spendable units only if the relevant asset-accounting rules independently establish that balance.

These figures must not be used to infer a spendable POINT balance, because POINT is not a spendable asset.

The example illustrates why score history and asset balances must remain separate.

---

# 9. Historical Growth and Value Index

The value index used for reward calculations must follow the approved source-transition policy.

## 9.1 Before Official Exchange Listing

Before official listing of 2FUNC on recognized, reputable global exchanges, the internal approved base index determined by 2FUN is the applicable value-index source.

The confidential base price is an internal calculation input. It must never be disclosed to users through public interfaces, APIs, reports or reward explanations.

## 9.2 After Official Exchange Listing

After official listing on recognized, reputable global exchanges, the market index supplied through Tufan Exchange becomes the applicable source for new calculations.

Tufan Exchange must prioritize CoinMarketCap and then use other available reputable price providers under its source policy.

The transition from the internal base index to the market index must have an explicitly recorded approval, effective date and time.

Historical base-index observations and calculations must remain preserved. The transition must not rewrite historical records or change the internal base price.

## 9.3 Missing or Interrupted Market Data

If no valid market price is available before official listing, the approved internal base index remains the applicable source.

If the market data source becomes unavailable after listing, the fallback is the one-month average price obtained from Tufan Exchange and reputable price-provider websites under the approved fallback methodology.

Source validity, observation time, missing-data status and fallback selection must be recorded.

## 9.4 Permanent Index History

Every index observation must be permanently preserved and must not be modified or deleted.

For each daily reward calculation, record at least:

- Index value.
- Source/provider.
- Observation and receipt time.
- Recording time.
- Applicable source-policy version.
- Calculation basis and relevant reference observations.
- Whether the observation was primary or fallback data.

Reports must support historical comparison, including the index applicable when a user joined, the current applicable index and the history of index changes.

New observations affect only calculations governed by the applicable policy. Historical corrections require a separate authorized correction event.

Any authorized historical correction must be recorded as a separate append-only event linked to the original record. It must never modify, overwrite or delete the original observation or calculation record.

# 10. UVI Responsibilities

UVI is the Universal Value computational engine.

UVI is not the general economic authority and must not independently invent economic policy.

Its responsibilities include:

- Calculating value-based rewards.
- Applying approved conversion ratios.
- Calculating eligible settlement amounts.
- Enforcing the applicable value and settlement policies.
- Producing traceable calculation results.
- Preserving calculation inputs and policy versions.
- Preventing repeated use of the same settlement entitlement.
- Providing evidence needed by downstream accounting and issuance components.

Economic policy and governance rules determine which calculations and conversions are permitted.

AI may provide recommendations but is not the final policy or issuance authority.

## 10.1 Existing UVI Integration Direction

The established integration direction is:

`EventBus -> Activity Validation -> POINT Ledger -> UVI Pipeline -> Settlement/Transaction -> Value Ledger`

The relevant existing UVI infrastructure includes:

`platform_core/universal_value/`

Known component groups include:

- `core/`
- `pipeline/`
- `policies/`
- `converters/`
- `ledger/`
- `transactions/`
- `events/`
- `integrations/`
- `adapters/`

The snapshot records the intended architecture; it does not assert that all described settlement behavior is already implemented.

Implementation must extend the existing UVI infrastructure where appropriate instead of creating an unnecessary competing value engine.

---

# 11. Accounting, Ledger and Event Integrity

The system must maintain distinct records for:

1. Base-point activity history.
2. Value-point calculation history.
3. Outstanding settlement entitlements.
4. Completed settlement records.
5. Economic asset balances and transfers.
6. 2FUNC issuance and supply accounting.

A single field must not be used to represent multiple incompatible concepts.

Each valid activity and settlement must have a unique identifier.

Duplicate events must not produce duplicate rewards, duplicate settlements or duplicate issuance.

Corrections must be recorded as traceable events.

Runtime accounting must have a clearly defined source of truth. In the existing 2FUN architecture, SQLite is used as a runtime/source-of-truth store for applicable internal system data, while the blockchain is authoritative for actual on-chain 2FUNC issuance and transactions.

JSON may be used for configuration, snapshots and historical artifacts, but must not silently replace the authoritative runtime ledger.

The central EventBus must be used for the appropriate cross-component event communication. Hidden direct dependencies must not bypass ownership and policy boundaries.

---

# 12. 2FUNC Supply and Issuance Controls

## 12.1 Maximum Supply

The approved total 2FUNC supply is:

`14,441,417,005,600` base units.

The implementation must preserve the authoritative supply definition and must not exceed the approved maximum supply.

## 12.2 Ten-Stage Release Plan

The planned supply release consists of 10 stages.

- Each stage represents 10% of the supply remaining after the preceding stage's allocation.
- Each successive stage must begin at least six months after the preceding stage begins.
- The next stage becomes eligible for release only after at least 90% of the preceding stage's issuance has been completed.
- All stages together remain subject to the single approved maximum supply.

The release mechanism must record stage identity, allocation, issuance progress, start time, eligibility and release authorization.

Premine is zero. One hundred percent of the approved supply is sourced from mining.

Stage allocation or release must not be confused with actual on-chain issuance. Every issuance must comply with the supply cap and authorized issuance process.

## 12.3 Allocation Versus Issuance

The architecture must distinguish:

- `allocated`: an entitlement or allocation recorded by the internal system.
- `issued/minted`: 2FUNC actually created on-chain.
- `transferred`: existing 2FUNC moved between accounts.
- `burned`: 2FUNC destroyed under applicable protocol rules.

Internal allocation does not automatically constitute on-chain issuance.

Burning must not automatically authorize re-minting unless an explicit approved protocol rule permits it.

## 12.4 Supply Exhaustion and Outstanding Rewards

Eligible reward liabilities must ordinarily remain within the authorized supply-release capacity and must never authorize issuance beyond the maximum supply.

If eligible reward liabilities exceed the currently available permitted issuance capacity:

1. First, use eligible ecosystem revenues to fund the outstanding obligations. These revenues include transaction gas fees, user upgrade fees, update fees and other approved ecosystem service or operational revenues.
2. If those revenues are insufficient, the unpaid reward remains `PENDING` until the next supply stage becomes eligible and is released.
3. The system must preserve the outstanding liability and its original entitlement history.
4. No funding or deferral mechanism may authorize issuance beyond the maximum supply.

Ecosystem revenue used to satisfy obligations is not permission to mint additional 2FUNC beyond the approved supply.

## 12.5 On-Chain and Off-Chain Boundary

The game and UVI should not place all gameplay and colony calculations directly inside the token contract.

The intended separation is:

`Game / Validated Activity`
-> `POINT Ledger`
-> `UVI Calculation`
-> `Approved Settlement and Issuance Policy`
-> `Authorized Issuance Interface`
-> `2FUNC Smart Contract`

The contract must enforce applicable on-chain supply and authorization constraints.

The mechanism used to authorize or relay eligible issuance must be specified and secured before deployment.

# 13. Conversion Costs and Gas Fees

A conversion does not necessarily require a separate blockchain transaction.

The implementation must distinguish between:

- Internal ledger conversion.
- Internal settlement accounting.
- On-chain asset transfer.
- On-chain minting.
- On-chain contract execution.

Internal operations may be recorded without a separate on-chain transaction, depending on the implementation.

Operations requiring blockchain execution may incur gas fees unless a supported fee-sponsorship, batching or transaction-abstraction mechanism is implemented.

The daily settlement design is intended to reduce unnecessary repeated user actions and avoid leaving eligible POINT-derived value indefinitely unsettled.

It does not, by itself, guarantee that every conversion is gas-free.

The exact settlement execution model and responsibility for gas fees must be defined in the relevant implementation specification.

---

# 14. Rank, Governance and Economic Eligibility

Rank eligibility, base-point progression, value-point calculation, settlement eligibility and 2FUNC issuance are separate decisions.

A user's rank must be evaluated against the specific requirements defined for that rank.

If a position requires a cumulative base-point threshold, the system must verify that threshold using valid base-point history.

A discrepancy between the recorded base-point history and a rank claim must trigger the applicable validation and correction process.

A rank or governance position must not independently authorize unrestricted token issuance.

Governance and approved rules retain final authority over policy.

AI remains advisory-only.

---

# 15. Decision Status and Remaining Implementation Specifications

The following economic decisions have been approved and are binding architectural rules for subsequent implementation. Implementation details not specified here must be completed without contradicting these decisions.

## 15.1 Value-Reward Formula

Approved:

`AdjustedReward = BaseReward * (ReferencePrice / CurrentPrice)`

The formula determines value-based `value_points`, not the user's base POINT history.

## 15.2 POINT-to-Drika Settlement

Approved:

- Four eligible value_points correspond computationally to one Drika.
- POINT is not a spendable or transferable asset.
- A remainder smaller than four must carry forward to the next eligible day.
- Base-point history must remain unchanged by settlement.

## 15.3 Value Index

Approved source policy:

- Before recognized global exchange listing: 2FUN's approved internal base index.
- After official listing: market index supplied by Tufan Exchange, prioritizing CoinMarketCap and then other reputable available providers.
- Missing market data: one-month average from Tufan Exchange and reputable price-provider websites.
- Index history is permanent, immutable and undeletable.
- Source transition time and each daily calculation's index value, source, timestamps and calculation basis must be recorded.
- The confidential base price must not be publicly disclosed.

## 15.4 Settlement Destinations and Timing

Approved destinations: Drika, SHIR, ΣSHIR, 2FUNC and Drik.

Both persistent user preference and manual daily selection are supported. Drika is the default when no valid selection exists.

The user window is 22:30–23:30. Automatic Drika settlement follows during 23:30–24:00. The production time zone must be explicitly configured.

## 15.5 Settlement Failure and Recovery

Approved:

- Preserve successful portions and retry only unsuccessful portions.
- Use `UNKNOWN` when transfer completion is uncertain.
- Reconcile the ledger and transaction identifier before any retry of an `UNKNOWN` portion.
- Maximum 10 automatic attempts per cycle.
- After 10 attempts, the remaining portion stays `PENDING` until a user retry request.
- Each user retry request begins a new cycle of up to 10 automatic attempts.
- Report to support after three unsuccessful user-requested retry cycles.
- Use unique identifiers for daily settlements and, where applicable, portions, attempts and retry cycles.
- Prevent duplicate execution across retries, restarts and disconnections.

## 15.6 Supply Release

Approved:

- Ten stages.
- Each stage is 10% of the supply remaining after the preceding stage's allocation.
- At least six months between the start of successive stages.
- At least 90% issuance completion of the preceding stage before the next stage is released.
- Zero premine.
- One hundred percent of supply sourced from mining.
- The maximum supply must never be exceeded.

## 15.7 Supply Shortage

Approved: use eligible ecosystem service and operational revenues first. If these are insufficient, unpaid rewards remain `PENDING` until the next eligible release stage. No exception to the maximum supply is permitted.

## 15.8 Internal Ecosystem Valuation

The central value ledger is based on Drika, and the ecosystem determines the internal transactional value at which its value assets are accepted for eligible in-ecosystem transactions.

This internal transactional valuation is independent of the mathematical equivalent derived from the confidential base price.

It is an internal ecosystem valuation policy, not by itself a public market price or a USD redemption promise.

The confidential base price must not be exposed to users.

## 15.9 Redemption, Reserve and External Liquidity Boundary

Internal ecosystem valuation must not be interpreted as an automatic guarantee of external redemption, USD conversion, reserve backing or market liquidity.

Any such external commitment must be governed only by its separately approved formal policy. This snapshot does not create or imply an additional redemption or reserve guarantee.

## 15.10 Previously Settled Rewards and Fraud
Approved recovery principles:
- Reverse fraudulent rewards not yet transferred to the user wallet and impose the applicable penalty.
- If fraudulent rewards have been transferred to the user wallet or spent, block all ecosystem assets held by the user pending final determination.
- Following proof of the violation and governance-team approval, allocate the original violation amount, applicable penalty and assessed damages from blocked assets.
- Release only the excess balance remaining after the approved obligations have been allocated.
- If blocked assets are insufficient, record the outstanding balance and allocate a portion of eligible future rewards and ecosystem assets toward settlement until the debt is fully paid.
- Apply separately approved governance rules to the allocation of future rewards and assets.
- Use uniquely identified, idempotent reversal transactions linked to original transactions where applicable.
- Preserve all original transactions and historical records.
- Require governing-board approval for confiscation for the benefit of the ecosystem.
- Preserve evidence, decision history and the affected user opportunity to object before final determination.
- Record every correction, reversal, allocation, repayment and release as a new permanent ledger event.

Penalty and damages formulas, allocation rates, deadlines and detailed adjudication procedures must follow separately approved governance rules; no numerical formula is invented here.
## 15.11 Remaining Implementation Specifications

Production implementation must still specify technical details such as the exact production time-zone identifier, provider validation thresholds, numerical representation and minimum asset precision, detailed retry-state transitions, issuance authorization and contract security.

These specifications must implement the approved decisions above and must not reopen or contradict them without a formally approved architecture change.

# 16. Consolidated Decisions

The following decisions are approved and recorded in this snapshot.

1. POINT means base activity and progression points unless explicitly qualified.
2. Four eligible value_points correspond computationally to one Drika.
3. POINT is not a spendable or transferable asset.
4. A value_points remainder smaller than four carries forward to the next eligible day.
5. One SHIR equals 250 Drika and 1,000 POINT.
6. One ΣSHIR equals 10 SHIR, 2,500 Drika and 10,000 POINT.
7. One 2FUNC equals 2 ΣSHIR, 5,000 Drika and 20,000 POINT under the computational reference.
8. One Drik equals 2,000,000 2FUNC.
9. Drika is the value asset, default settlement destination and base unit of the central value ledger.
10. The approved value-reward formula is `AdjustedReward = BaseReward * (ReferencePrice / CurrentPrice)`.
11. BaseReward and historical base-point progression remain distinct from value-based rewards.
12. Before recognized global exchange listing, the approved internal base index is used.
13. After official listing, Tufan Exchange supplies the market index, prioritizing CoinMarketCap and then other reputable available providers.
14. Missing market data uses the approved one-month average fallback.
15. Index history is permanent, immutable and undeletable, including source, timestamps and calculation basis.
16. The confidential base price must never be exposed through public user-facing surfaces.
17. Internal ecosystem transactional valuation is independent of the mathematical equivalent derived from the confidential base price.
18. Internal valuation alone does not promise USD redemption, external liquidity or reserve backing.
19. Settlement destinations are Drika, SHIR, ΣSHIR, 2FUNC and Drik.
20. Users may save a destination preference or select a destination manually each day.
21. Drika is the default destination when no valid selection exists.
22. The user settlement window is 22:30–23:30, followed by automatic Drika settlement from 23:30–24:00.
23. Production settlement time zone must be explicitly configured.
24. Successful settlement portions are preserved; only failed portions are retried.
25. An `UNKNOWN` transfer must be reconciled against the ledger and transaction identifier before retry.
26. Each automatic retry cycle permits at most 10 attempts; a new cycle requires a user retry request.
27. After three unsuccessful user-requested retry cycles, the issue is reported to support.
28. Daily settlements and their portions, attempts and retry cycles must be uniquely traceable.
29. Supply release consists of 10 stages, each representing 10% of the supply remaining after the preceding allocation.
30. Successive stages start at least six months apart; the next stage requires at least 90% issuance completion of the preceding stage.
31. Premine is zero and 100% of the approved supply is sourced from mining.
32. Ecosystem revenues may fund outstanding reward obligations when permitted issuance capacity is insufficient.
33. Remaining unpaid rewards stay `PENDING` until the next eligible release stage if ecosystem revenues are insufficient.
34. The maximum supply must never be exceeded.
35. Fraudulent rewards not yet transferred to the user wallet are reversed, and the applicable penalty is imposed.
36. If fraudulent rewards have been transferred to the user wallet or spent, the user ecosystem assets are blocked pending final determination.
37. If the violation is proven and approved by the governance team, the original violation amount, applicable penalty and assessed damages are allocated from blocked assets; only the remaining excess balance is released. If blocked assets are insufficient, the outstanding balance must be recorded and a portion of eligible future rewards and ecosystem assets must be allocated toward settlement until the debt is fully paid, under separately approved governance rules.
38. Confiscation of blocked assets for the benefit of the ecosystem is separate from debt recovery and requires independent governing-board approval.
39. Fraud decisions require evidence, traceability and an opportunity for the user to object before final determination.
40. Historical records are preserved; corrections and recovery actions are recorded as new permanent events.
41. Governance and approved rules retain final policy authority; AI remains advisory-only.
42. Technical implementation specifications must comply with these approved economic decisions.

# 17. Next Implementation Sequence

The next implementation work must follow the approved economic architecture and proceed in controlled stages.

1. Confirm this snapshot as the economic architecture reference.
2. Map the approved value-reward formula and index inputs to the existing UVI calculation path.
3. Verify POINT remainder carry-forward and Drika-based settlement calculations.
4. Implement the five settlement destinations, allowing users either to save a destination preference or manually select a destination each day.
5. Configure the production time zone and the 22:30–23:30 user window and 23:30–24:00 automatic fallback.
6. Implement settlement identifiers, partial-success preservation, `UNKNOWN` reconciliation and the approved retry cycles.
7. Implement permanent value-index observations, source transitions and the approved missing-data fallback.
8. Implement the ten-stage supply-release rules, issuance threshold and maximum-supply enforcement.
9. Implement the approved supply-shortage funding and `PENDING` reward handling.
10. Implement reversal and penalties for fraudulent rewards not yet transferred to the user wallet; ecosystem-asset blocking pending determination when rewards have been transferred or spent; and, upon proof of violation and governance-team approval, allocation of the violation amount, penalty and damages from blocked assets, releasing only the excess balance. If blocked assets are insufficient, record the outstanding balance and allocate a portion of eligible future rewards and ecosystem assets toward settlement until the debt is fully paid, under separately approved governance rules. Confiscation of blocked assets for the benefit of the ecosystem must remain a separate action and requires independent governing-board approval.
11. Ensure internal ecosystem valuation is kept separate from confidential base-price disclosure and external redemption commitments.
12. Validate calculations, accounting history, settlement recovery, fraud recovery and supply-cap boundaries using the existing source and test infrastructure.
13. Complete remaining technical specifications and security reviews before production deployment.

Implementation must reuse the existing 2FUN and UVI architecture where appropriate. It must not create a parallel economic engine, duplicate ledger or competing source of truth.

This architecture snapshot records approved design decisions. It does not assert that every described mechanism is already implemented, tested or production-verified.

# End of Snapshot
