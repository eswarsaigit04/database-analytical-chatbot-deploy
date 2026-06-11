SELECT `segment` AS segment, ROUND(SUM(`sales`),2) AS segment_sales
FROM `defaultdb`.`sample_superstore`
GROUP BY segment
ORDER BY segment_sales DESC