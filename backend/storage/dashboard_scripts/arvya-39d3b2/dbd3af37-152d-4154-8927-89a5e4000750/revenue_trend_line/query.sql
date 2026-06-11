SELECT DATE_TRUNC('month', published_timestamp)::DATE AS month,
       ROUND(SUM(price * num_subscribers)::NUMERIC, 2) AS total_revenue
FROM public.udemy_online_education_courses_dataset
GROUP BY 1
ORDER BY 1