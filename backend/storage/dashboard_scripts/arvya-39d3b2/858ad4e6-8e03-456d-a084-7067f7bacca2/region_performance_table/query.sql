SELECT `region` AS region,
       ROUND(SUM(`sales`),2) AS total_sales,
       ROUND(SUM(`profit`),2) AS total_profit,
       ROUND(SUM(`profit`)/NULLIF(SUM(`sales`),0)*100,2) AS margin,
       COUNT(*) AS orders
FROM `defaultdb`.`sample_superstore`
GROUP BY region
ORDER BY total_sales DESC