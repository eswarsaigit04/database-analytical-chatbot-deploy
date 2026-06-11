SELECT category AS category,
       ROUND(SUM(sales), 2) AS total_sales
 FROM `defaultdb`.`sample_superstore`
 GROUP BY category
 ORDER BY total_sales DESC