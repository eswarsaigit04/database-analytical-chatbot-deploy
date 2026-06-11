SELECT `ship_mode` AS ship_mode, ROUND(SUM(`sales`),2) AS mode_sales
FROM `defaultdb`.`sample_superstore`
GROUP BY ship_mode
ORDER BY mode_sales DESC