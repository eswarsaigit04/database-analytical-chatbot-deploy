SELECT `category` AS category, ROUND(SUM(`sales`),2) AS category_sales
FROM `defaultdb`.`sample_superstore`
GROUP BY category
ORDER BY category_sales DESC