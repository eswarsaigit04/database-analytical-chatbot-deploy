SELECT category AS category,
       ROUND(AVG(rating)::NUMERIC, 2) AS avg_rating
FROM public.synthetic_dataset
GROUP BY category
ORDER BY avg_rating DESC