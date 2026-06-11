SELECT category AS category,
       ROUND(AVG(discount)::NUMERIC, 2) AS avg_discount
FROM public.synthetic_dataset
GROUP BY category
ORDER BY avg_discount DESC