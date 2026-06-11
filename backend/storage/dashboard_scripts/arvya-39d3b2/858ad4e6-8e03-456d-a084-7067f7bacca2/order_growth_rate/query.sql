WITH buckets AS (
  SELECT DATE_FORMAT(order_date, '%Y-%m') AS period,
         COUNT(DISTINCT order_id) AS bucket_total
  FROM `defaultdb`.`sample_superstore`
  GROUP BY 1
),
lagged AS (
  SELECT bucket_total,
         LAG(bucket_total) OVER (ORDER BY period) AS prev_bucket
  FROM buckets
)
SELECT ROUND(AVG((bucket_total - prev_bucket) / NULLIF(prev_bucket, 0) * 100), 2) AS value
FROM lagged
WHERE prev_bucket IS NOT NULL