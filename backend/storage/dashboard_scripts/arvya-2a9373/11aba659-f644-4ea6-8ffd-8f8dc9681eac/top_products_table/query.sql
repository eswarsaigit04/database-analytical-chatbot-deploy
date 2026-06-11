WITH product_agg AS (
  SELECT product_id, product_name,
         ROUND(SUM(sales),2) AS sales_total,
         ROUND(SUM(profit),2) AS profit_total,
         ROUND(SUM(profit)/NULLIF(SUM(sales),0)*100,2) AS margin_percentage,
         ROW_NUMBER() OVER (ORDER BY SUM(sales) DESC) AS rn
  FROM `defaultdb`.`retail_supply_chain_sales_dataset`
  GROUP BY product_id, product_name
)
SELECT product_id, product_name, sales_total, profit_total, margin_percentage
FROM product_agg
WHERE rn <= 10