-- Month-end receivables batch. SYNTHETIC sample written for this demo, SQLite dialect.
-- Run date is fixed at 2026-11-30 so results are repeatable.

-- Step 1: validate every invoice. The first failing rule wins.
CREATE TEMP TABLE checked AS
SELECT i.invoice_id, i.customer_id, i.amount, i.issue_date, i.due_date, i.paid_date, i.status,
       COALESCE(c.tier, 'STD') AS tier,
       COALESCE(c.tax_rate, 0) AS tax_rate,
       COALESCE(c.credit_hold, 'N') AS credit_hold,
       CASE
         WHEN c.customer_id IS NULL THEN 'REJECT_NO_CUSTOMER'
         WHEN i.status = 'CANCELLED' THEN 'SKIP_CANCELLED'
         WHEN i.amount IS NULL OR i.amount <= 0 THEN 'REJECT_AMOUNT'
         WHEN julianday(i.issue_date) IS NULL OR julianday(i.due_date) IS NULL THEN 'REJECT_DATE'
         WHEN i.paid_date IS NOT NULL AND julianday(i.paid_date) IS NULL THEN 'REJECT_DATE'
         WHEN julianday(i.due_date) < julianday(i.issue_date) THEN 'REJECT_DATE'
         ELSE 'OK'
       END AS result
FROM invoices i
LEFT JOIN customers c ON c.customer_id = i.customer_id;

-- Step 2: days late, measured to the payment date or the run date
CREATE TEMP TABLE aged AS
SELECT *,
       CASE WHEN result = 'OK'
            THEN MAX(0, CAST(julianday(COALESCE(paid_date, '2026-11-30')) - julianday(due_date) AS INTEGER))
       END AS days_late,
       CASE WHEN tier = 'GOLD' THEN 10 ELSE 5 END AS grace_days
FROM checked;

-- Step 3: customers with three or more unpaid valid invoices
CREATE TEMP TABLE busy AS
SELECT customer_id
FROM aged
WHERE result = 'OK' AND paid_date IS NULL
GROUP BY customer_id
HAVING COUNT(*) >= 3;

-- Step 4: late fee and discounts
CREATE TEMP TABLE priced AS
SELECT a.*,
       CASE
         WHEN result <> 'OK' OR days_late <= grace_days THEN 0
         WHEN days_late <= 30 THEN amount * 0.015
         WHEN days_late <= 60 THEN amount * 0.035
         ELSE amount * 0.05
       END AS base_fee,
       CASE
         WHEN result <> 'OK' THEN 0
         WHEN paid_date IS NOT NULL AND julianday(paid_date) - julianday(issue_date) <= 10
              THEN amount * 0.02
         WHEN amount >= 1000 AND a.customer_id IN (SELECT customer_id FROM busy)
              THEN amount * 0.01
         ELSE 0
       END AS discount
FROM aged a;

-- Step 5: GOLD pays half, then apply the minimum fee of 2 and the cap of 250
CREATE TEMP TABLE final AS
SELECT *,
       CASE
         WHEN base_fee = 0 THEN 0
         ELSE MIN(250, MAX(2, CASE WHEN tier = 'GOLD' THEN base_fee * 0.5 ELSE base_fee END))
       END AS late_fee
FROM priced;

-- Step 6: output, including rejected records
SELECT invoice_id, result, days_late,
       ROUND(late_fee, 2) AS late_fee,
       ROUND(discount, 2) AS discount,
       CASE WHEN result = 'OK'
            THEN ROUND((amount - discount) * (1 + tax_rate) + late_fee, 2)
       END AS total_due,
       CASE
         WHEN result <> 'OK' THEN 'REVIEW'
         WHEN credit_hold = 'Y' THEN 'HOLD'
         WHEN days_late > 60 AND amount >= 500 AND paid_date IS NULL THEN 'COLLECTIONS'
         ELSE 'NORMAL'
       END AS action
FROM final
ORDER BY invoice_id;