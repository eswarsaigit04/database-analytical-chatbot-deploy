SELECT `product_name` AS product_name, ROUND(SUM(`sales`),2) AS total_sales
FROM `defaultdb`.`sample_superstore`
GROUP BY product_name
ORDER BY total_sales DESC