-- Turns on SQL Server change data capture for the catalog tables the new service owns reads for.
-- The monolith keeps writing as before; capture jobs read the transaction log (no triggers, no app change).
USE [Microsoft.eShopOnWeb.CatalogDb];
IF (SELECT is_cdc_enabled FROM sys.databases WHERE name = DB_NAME()) = 0
    EXEC sys.sp_cdc_enable_db;

-- The capture job scans the log every 5 s by default, which put CDC freshness at 4.0 s median (measured).
-- Create the job ourselves with 1 s polling before any table enable creates it with the default: changing it
-- afterwards needs a stop and start, and that raced with SQL Server Agent's own asynchronous start on a fresh
-- database ("not currently running", "already running", "already has a pending request").
-- msdb.dbo.cdc_jobs only exists after the server's first CDC job, so read it through dynamic SQL.
DECLARE @has_job bit = 0, @interval int = NULL;
IF OBJECT_ID('msdb.dbo.cdc_jobs') IS NOT NULL
    EXEC sp_executesql N'SELECT @h = 1, @iv = pollinginterval FROM msdb.dbo.cdc_jobs
                         WHERE database_id = DB_ID() AND job_type = N''capture''',
         N'@h bit OUTPUT, @iv int OUTPUT', @h = @has_job OUTPUT, @iv = @interval OUTPUT;
IF @has_job = 0
    EXEC sys.sp_cdc_add_job @job_type = N'capture', @pollinginterval = 1;   -- also starts it
ELSE IF @interval <> 1
BEGIN
    -- A database set up by an older version of this script: change the interval and restart once.
    EXEC sys.sp_cdc_change_job @job_type = N'capture', @pollinginterval = 1;
    BEGIN TRY EXEC sys.sp_cdc_stop_job @job_type = N'capture'; END TRY BEGIN CATCH END CATCH;
    WAITFOR DELAY '00:00:05';   -- stopping is asynchronous
    BEGIN TRY EXEC sys.sp_cdc_start_job @job_type = N'capture'; END TRY BEGIN CATCH END CATCH;
END;

IF NOT EXISTS (SELECT 1 FROM cdc.change_tables WHERE source_object_id = OBJECT_ID('dbo.Catalog'))
    EXEC sys.sp_cdc_enable_table @source_schema = 'dbo', @source_name = 'Catalog', @role_name = NULL, @supports_net_changes = 0;
IF NOT EXISTS (SELECT 1 FROM cdc.change_tables WHERE source_object_id = OBJECT_ID('dbo.CatalogBrands'))
    EXEC sys.sp_cdc_enable_table @source_schema = 'dbo', @source_name = 'CatalogBrands', @role_name = NULL, @supports_net_changes = 0;
IF NOT EXISTS (SELECT 1 FROM cdc.change_tables WHERE source_object_id = OBJECT_ID('dbo.CatalogTypes'))
    EXEC sys.sp_cdc_enable_table @source_schema = 'dbo', @source_name = 'CatalogTypes', @role_name = NULL, @supports_net_changes = 0;
SELECT t.name AS captured_table FROM cdc.change_tables ct JOIN sys.tables t ON t.object_id = ct.source_object_id;
EXEC sp_executesql N'SELECT job_type, pollinginterval FROM msdb.dbo.cdc_jobs WHERE database_id = DB_ID()';
