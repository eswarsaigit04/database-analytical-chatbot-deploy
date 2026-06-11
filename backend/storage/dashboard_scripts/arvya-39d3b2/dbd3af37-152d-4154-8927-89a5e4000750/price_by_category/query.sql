SELECT category AS category,
       ROUND(AVG(price)::NUMERIC, 2) AS avg_price
FROM public.synthetic_dataset
GROUP BY category
ORDER BY avg_price DESC