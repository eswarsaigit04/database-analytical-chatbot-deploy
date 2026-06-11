SELECT category AS category,
       ROUND(AVG(price)::NUMERIC, 2) AS avg_price,
       ROUND(AVG(discount)::NUMERIC, 2) AS avg_discount,
       ROUND(AVG(rating)::NUMERIC, 2) AS avg_rating,
       COUNT(*) AS count,
       ROUND(AVG(CASE WHEN stock='In Stock' THEN 1.0 ELSE 0 END) * 100::NUMERIC, 2) AS in_stock_rate,
       ROUND(AVG(CASE WHEN rating IS NOT NULL THEN 1.0 ELSE 0 END) * 100::NUMERIC, 2) AS rating_coverage_rate
FROM public.synthetic_dataset
GROUP BY category