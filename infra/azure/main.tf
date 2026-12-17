# Azure target for the strangler-fig stack: Container Apps for gateway, flagd, catalog, Debezium and the
# monolith; Azure SQL Database (CDC needs S3 or higher), PostgreSQL Flexible Server, Event Hubs (Kafka API).
terraform {
  required_version = ">= 1.9"
  required_providers {
    azurerm = { source = "hashicorp/azurerm", version = "~> 4.0" }
    random  = { source = "hashicorp/random", version = "~> 3.6" }
  }
}

provider "azurerm" {
  features {}
}

variable "location" { default = "westeurope" }
variable "prefix" { default = "eshop-mod" }
variable "image_tag" { default = "latest" }
variable "registry" { description = "Container registry host, e.g. myacr.azurecr.io" }

resource "azurerm_resource_group" "rg" {
  name     = "${var.prefix}-rg"
  location = var.location
}

resource "random_password" "sql" {
  length  = 24
  special = true
}
resource "random_password" "pg" {
  length  = 24
  special = false
}

resource "azurerm_log_analytics_workspace" "logs" {
  name                = "${var.prefix}-logs"
  location            = azurerm_resource_group.rg.location
  resource_group_name = azurerm_resource_group.rg.name
  sku                 = "PerGB2018"
  retention_in_days   = 30
}

# ---------- data ----------
resource "azurerm_mssql_server" "sql" {
  name                          = "${var.prefix}-sql"
  resource_group_name           = azurerm_resource_group.rg.name
  location                      = azurerm_resource_group.rg.location
  version                       = "12.0"
  administrator_login           = "eshopadmin"
  administrator_login_password  = random_password.sql.result
  minimum_tls_version           = "1.2"
  public_network_access_enabled = false
}

resource "azurerm_mssql_database" "catalog" {
  name      = "Microsoft.eShopOnWeb.CatalogDb"
  server_id = azurerm_mssql_server.sql.id
  sku_name  = "S3" # lowest DTU tier with change data capture
}

resource "azurerm_mssql_database" "identity" {
  name      = "Microsoft.eShopOnWeb.Identity"
  server_id = azurerm_mssql_server.sql.id
  sku_name  = "S0"
}

resource "azurerm_postgresql_flexible_server" "pg" {
  name                          = "${var.prefix}-pg"
  resource_group_name           = azurerm_resource_group.rg.name
  location                      = azurerm_resource_group.rg.location
  version                       = "16"
  administrator_login           = "catalog"
  administrator_password        = random_password.pg.result
  sku_name                      = "B_Standard_B1ms"
  storage_mb                    = 32768
  zone                          = "1"
  public_network_access_enabled = false
}

resource "azurerm_postgresql_flexible_server_database" "catalog" {
  name      = "catalog"
  server_id = azurerm_postgresql_flexible_server.pg.id
}

# Event Hubs Standard exposes the Kafka protocol: Debezium and the Rust consumer use it unchanged.
resource "azurerm_eventhub_namespace" "kafka" {
  name                = "${var.prefix}-ehns"
  location            = azurerm_resource_group.rg.location
  resource_group_name = azurerm_resource_group.rg.name
  sku                 = "Standard"
  capacity            = 1
}

# ---------- apps ----------
resource "azurerm_container_app_environment" "env" {
  name                       = "${var.prefix}-env"
  location                   = azurerm_resource_group.rg.location
  resource_group_name        = azurerm_resource_group.rg.name
  log_analytics_workspace_id = azurerm_log_analytics_workspace.logs.id
}

locals {
  apps = {
    gateway   = { image = "gateway", cpu = 0.5, memory = "1Gi", min = 2, max = 10, external = true, port = 8080 }
    catalog   = { image = "catalog", cpu = 0.25, memory = "0.5Gi", min = 2, max = 10, external = false, port = 8080 }
    publicapi = { image = "publicapi", cpu = 0.5, memory = "1Gi", min = 1, max = 4, external = false, port = 8080 }
    web       = { image = "web", cpu = 0.5, memory = "1Gi", min = 1, max = 4, external = false, port = 8080 }
    flagd     = { image = "flagd", cpu = 0.25, memory = "0.5Gi", min = 1, max = 2, external = false, port = 8013 }
    connect   = { image = "debezium-connect", cpu = 1, memory = "2Gi", min = 1, max = 1, external = false, port = 8083 }
  }
}

resource "azurerm_container_app" "app" {
  for_each                     = local.apps
  name                         = "${var.prefix}-${each.key}"
  resource_group_name          = azurerm_resource_group.rg.name
  container_app_environment_id = azurerm_container_app_environment.env.id
  revision_mode                = "Single"

  template {
    min_replicas = each.value.min
    max_replicas = each.value.max
    container {
      name   = each.key
      image  = "${var.registry}/${each.value.image}:${var.image_tag}"
      cpu    = each.value.cpu
      memory = each.value.memory
    }
    http_scale_rule {
      name                = "http"
      concurrent_requests = "100"
    }
  }

  ingress {
    external_enabled = each.value.external
    target_port      = each.value.port
    traffic_weight {
      latest_revision = true
      percentage      = 100
    }
  }
}

output "gateway_url" {
  value = "https://${azurerm_container_app.app["gateway"].ingress[0].fqdn}"
}
