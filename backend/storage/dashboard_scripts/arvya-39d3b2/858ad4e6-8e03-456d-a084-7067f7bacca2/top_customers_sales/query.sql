SELECT `customer_name` AS customer_name, ROUND(SUM(`sales`),2) AS total_sales
FROM `defaultdb`.`sample_superstore`
GROUP BY customer_name
ORDER BY total_sales DESC