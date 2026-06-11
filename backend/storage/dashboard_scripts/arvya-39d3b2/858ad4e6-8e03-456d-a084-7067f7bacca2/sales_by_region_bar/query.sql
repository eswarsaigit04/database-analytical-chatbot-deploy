SELECT region AS region,
       ROUND(SUM(sales), 2) AS total_sales
 FROM `defaultdb`.`sample_superstore`
 GROUP BY region
 ORDER BY total_sales DESC