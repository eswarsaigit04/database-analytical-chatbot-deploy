SELECT stock AS stock,
       COUNT(*) AS count
FROM public.synthetic_dataset
GROUP BY stock