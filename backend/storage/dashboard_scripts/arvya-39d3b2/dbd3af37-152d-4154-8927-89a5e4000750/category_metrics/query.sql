SELECT category AS category,
       SUM(price) AS total_price,
       AVG(price) AS avg_price,
       AVG(discount) AS avg_discount,
       AVG(rating) AS avg_rating
FROM public.synthetic_dataset
GROUP BY category
ORDER BY total_price DESC