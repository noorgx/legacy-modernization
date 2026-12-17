//! DTOs: the exact JSON contract of the monolith's PublicApi catalog read endpoints (camelCase).
use rust_decimal::Decimal;
use serde::Serialize;

#[derive(Serialize, Clone, Debug, PartialEq, sqlx::FromRow)]
#[serde(rename_all = "camelCase")]
pub struct CatalogItemDto {
    pub id: i32,
    pub name: String,
    pub description: Option<String>,
    /// A JSON number with the exact stored digits (91.76), as the monolith sends it; never a string or a float.
    #[serde(with = "rust_decimal::serde::arbitrary_precision")]
    pub price: Decimal,
    pub picture_uri: Option<String>,
    pub catalog_type_id: i32,
    pub catalog_brand_id: i32,
}

#[derive(Serialize, Clone, Debug)]
#[serde(rename_all = "camelCase")]
pub struct ListPagedCatalogItemResponse {
    pub catalog_items: Vec<CatalogItemDto>,
    pub page_count: i64,
}

#[derive(Serialize, Clone, Debug)]
#[serde(rename_all = "camelCase")]
pub struct GetByIdCatalogItemResponse {
    pub catalog_item: CatalogItemDto,
}

#[derive(Serialize, Clone, Debug, sqlx::FromRow)]
pub struct NamedDto {
    pub id: i32,
    pub name: String,
}

#[derive(Serialize, Clone, Debug)]
#[serde(rename_all = "camelCase")]
pub struct ListCatalogBrandsResponse {
    pub catalog_brands: Vec<NamedDto>,
}

#[derive(Serialize, Clone, Debug)]
#[serde(rename_all = "camelCase")]
pub struct ListCatalogTypesResponse {
    pub catalog_types: Vec<NamedDto>,
}

/// Same rule as the monolith: pageSize 0 means one page with everything.
pub fn page_count(total: i64, page_size: i64) -> i64 {
    if page_size > 0 {
        (total + page_size - 1) / page_size
    } else if total > 0 {
        1
    } else {
        0
    }
}

/// The monolith stores a placeholder host in PictureUri and swaps it per environment.
pub fn compose_pic_uri(template: Option<String>, base: &str) -> Option<String> {
    template.map(|t| t.replace("http://catalogbaseurltobereplaced", base))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn page_count_matches_monolith() {
        assert_eq!(page_count(12, 10), 2);
        assert_eq!(page_count(10, 10), 1);
        assert_eq!(page_count(0, 10), 0);
        assert_eq!(page_count(12, 0), 1);
        assert_eq!(page_count(0, 0), 0);
    }

    #[test]
    fn price_is_an_exact_json_number() {
        let i = CatalogItemDto {
            id: 1,
            name: "x".into(),
            description: None,
            price: "91.76".parse().unwrap(),
            picture_uri: None,
            catalog_type_id: 1,
            catalog_brand_id: 1,
        };
        assert!(
            serde_json::to_string(&i)
                .unwrap()
                .contains(r#""price":91.76,"#)
        );
    }

    #[test]
    fn picture_uri_rewritten() {
        let t = Some("http://catalogbaseurltobereplaced/images/products/1.png".to_string());
        assert_eq!(
            compose_pic_uri(t, "http://localhost:8000").unwrap(),
            "http://localhost:8000/images/products/1.png"
        );
        assert_eq!(compose_pic_uri(None, "x"), None);
    }
}
