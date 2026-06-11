SELECT segment AS segment,
       COUNT(*) AS order_count
 FROM `defaultdb`.`sample_superstore`
 GROUP BY segment