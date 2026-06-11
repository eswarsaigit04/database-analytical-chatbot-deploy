WITH ranked AS (
  SELECT course_title, price, num_subscribers, num_reviews, num_lectures, subject, content_duration, published_timestamp,
         ROW_NUMBER() OVER (ORDER BY num_subscribers DESC) AS rn
  FROM public.udemy_online_education_courses_dataset
)
SELECT course_title, price, num_subscribers, num_reviews, num_lectures, subject, content_duration, published_timestamp
FROM ranked
WHERE rn <= 50