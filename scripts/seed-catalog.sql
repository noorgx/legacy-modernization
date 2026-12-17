-- Grows the 12-item demo catalog to a realistic size (20,000 items) so load numbers mean something.
-- Ids come from EF Core's HiLo sequence (catalog_hilo, blocks of 10): insert above the current block, then
-- restart the sequence past the new ids so the monolith never hands out a taken id.
USE [Microsoft.eShopOnWeb.CatalogDb];
SET NOCOUNT ON;
DECLARE @have int = (SELECT COUNT(*) FROM dbo.Catalog);
IF @have < 20000
BEGIN
  DECLARE @base int = (SELECT MAX(Id) FROM dbo.Catalog) + 100;
  ;WITH n AS (SELECT TOP (20000 - @have) ROW_NUMBER() OVER (ORDER BY (SELECT 1)) AS i FROM sys.all_objects a CROSS JOIN sys.all_objects b)
  INSERT INTO dbo.Catalog (Id, Name, Description, Price, PictureUri, CatalogTypeId, CatalogBrandId)
  SELECT @base + i, CONCAT('Item ', i), CONCAT('Seeded item ', i), CAST(5 + (i % 9500) / 100.0 AS decimal(18,2)),
         CONCAT('http://catalogbaseurltobereplaced/images/products/', 1 + i % 12, '.png'),
         1 + i % (SELECT COUNT(*) FROM dbo.CatalogTypes), 1 + i % (SELECT COUNT(*) FROM dbo.CatalogBrands)
  FROM n;
  DECLARE @next bigint = (SELECT MAX(Id) FROM dbo.Catalog) + 100;
  EXEC ('ALTER SEQUENCE dbo.catalog_hilo RESTART WITH ' + @next);
END
SELECT COUNT(*) AS items FROM dbo.Catalog;
