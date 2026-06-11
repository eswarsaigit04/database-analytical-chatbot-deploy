SELECT DATE_FORMAT(`order_date`,'%Y-%m') AS order_month, ROUND(SUM(`sales`),2) AS monthly_sales
FROM `defaultdb`.`sample_superstore`
GROUP BY order_month
ORDER BY order_month ASC