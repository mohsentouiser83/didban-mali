import { expect, it } from "vitest";
import { exactSum, firstShortageDay, isNegativeAmount, negateAmount, reliableBalance } from "./cash-position";

const summary = (receivable: string, payable: string) => ({
  as_of: "2026-12-09",
  horizon_end: "2027-01-08",
  horizon_days: 30,
  receivable: { amount: receivable, count: 1, overdue_amount: "0", overdue_count: 0 },
  payable: { amount: payable, count: 1, overdue_amount: "0", overdue_count: 0 },
});

it("adds rial amounts exactly beyond the safe integer range", () => {
  expect(exactSum(["9007199254740993", "10"])).toBe("9007199254741003");
  expect(exactSum(["10", null])).toBeNull();
  expect(exactSum(["10.5"])).toBeNull();
  expect(negateAmount("-5")).toBe("5");
});

it("computes the reliable balance only when every input is known", () => {
  expect(reliableBalance("1000", summary("300", "1500"))).toBe("-200");
  expect(reliableBalance(null, summary("300", "1500"))).toBeNull();
  expect(reliableBalance("1000", null)).toBeNull();
});

it("finds the first projected day with a negative balance", () => {
  expect(isNegativeAmount("-0")).toBe(false);
  expect(firstShortageDay([
    { date: "2026-12-10", balance: "5" },
    { date: "2026-12-11", balance: null },
    { date: "2026-12-12", balance: "-1" },
    { date: "2026-12-13", balance: "-9" },
  ])?.date).toBe("2026-12-12");
  expect(firstShortageDay([{ date: "2026-12-10", balance: "0" }])).toBeNull();
});
