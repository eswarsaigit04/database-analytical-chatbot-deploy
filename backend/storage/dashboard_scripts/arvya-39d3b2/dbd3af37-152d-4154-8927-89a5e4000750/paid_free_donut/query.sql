SELECT is_paid AS is_paid,
       COUNT(*) AS course_count
FROM public.udemy_online_education_courses_dataset
GROUP BY is_paid