SELECT DATE_FORMAT(`order_date`,'%Y-%m') AS order_month, ROUND(AVG(DATEDIFF(`ship_date`,`order_date`)),1) AS monthly_avg_lead_time
FROM `defaultdb`.`sample_superstore`
WHERE `ship_date` IS NOT NULL AND `order_date` IS NOT NULL
GROUP BY order_month
ORDER BY order_month ASC