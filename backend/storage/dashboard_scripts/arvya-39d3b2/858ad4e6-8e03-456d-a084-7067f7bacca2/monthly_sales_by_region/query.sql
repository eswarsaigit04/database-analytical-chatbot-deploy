SELECT DATE_FORMAT(`order_date`,'%Y-%m') AS order_month, `region`, ROUND(SUM(`sales`),2) AS monthly_sales
FROM `defaultdb`.`sample_superstore`
GROUP BY order_month, region
ORDER BY order_month ASC, region ASC