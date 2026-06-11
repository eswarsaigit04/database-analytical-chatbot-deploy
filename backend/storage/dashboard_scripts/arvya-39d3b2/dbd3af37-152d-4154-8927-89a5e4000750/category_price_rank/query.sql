SELECT category AS category,
       ROUND(SUM(price)::NUMERIC, 2) AS total_price
FROM public.synthetic_dataset
GROUP BY category
ORDER BY total_price DESC