SELECT DATE_FORMAT(order_date, '%Y-%m') AS order_date,
       ROUND(SUM(sales), 2) AS total_sales
 FROM `defaultdb`.`sample_superstore`
 GROUP BY 1
 ORDER BY 1