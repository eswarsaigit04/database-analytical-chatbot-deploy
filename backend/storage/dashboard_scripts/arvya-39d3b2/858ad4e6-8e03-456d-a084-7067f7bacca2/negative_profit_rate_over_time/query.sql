SELECT DATE_FORMAT(`order_date`,'%Y-%m') AS order_month, ROUND(SUM(CASE WHEN `profit`<0 THEN 1 ELSE 0 END)/NULLIF(COUNT(*),0)*100,2) AS negative_rate
FROM `defaultdb`.`sample_superstore`
GROUP BY order_month
ORDER BY order_month ASC