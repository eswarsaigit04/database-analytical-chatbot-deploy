SELECT DATE_FORMAT(`order_date`,'%Y-%m') AS order_month, ROUND(AVG(`discount`) * 100,2) AS monthly_avg_discount
FROM `defaultdb`.`sample_superstore`
GROUP BY order_month
ORDER BY order_month ASC