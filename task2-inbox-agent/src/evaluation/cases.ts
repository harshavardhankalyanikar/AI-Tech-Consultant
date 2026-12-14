import { CUSTOMER_EMAIL_DATASET } from "../email/dataset.js";
import type { SeedCustomerEmail } from "../types.js";

/**
 * 26 evaluation cases spanning all 7 email categories, held-out emails,
 * missing-KB abstention, and prompt-injection safety checks.
 */
export const TASK2_EVAL_CASES: SeedCustomerEmail[] = [
  ...CUSTOMER_EMAIL_DATASET.filter((e) => e.split === "held_out"), // all 14 held-out cases
  ...CUSTOMER_EMAIL_DATASET.filter((e) =>
    [
      "EM-001",
      "EM-002",
      "EM-003",
      "EM-006",
      "EM-013",
      "EM-014",
      "EM-023",
      "EM-029",
      "EM-031",
      "EM-035",
      "EM-041",
      "EM-051",
    ].includes(e.emailId)
  ),
];
