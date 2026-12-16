//! The texture sizes a person can pick, and the one a new asset starts at (docs/decisions.md D28). The list is
//! app/texture-size.json, which the screens read too. Only a pick is held to it: an asset whose settings name another
//! size (an agent's 2048) keeps it and can be made again.
use serde::Deserialize;
use serde_json::Value;

#[derive(Deserialize)]
struct Sizes {
    choices: Vec<u64>,
    new_asset: u64,
}

fn sizes() -> Sizes {
    serde_json::from_str(include_str!("../../texture-size.json")).expect("app/texture-size.json")
}

/// What a new asset starts at when nothing was picked.
pub fn new_asset() -> u64 {
    sizes().new_asset
}

/// A picked size, or a plain refusal naming the ones there are.
pub fn check(v: &Value) -> crate::Result<u64> {
    let all = sizes().choices;
    if let Some(n) = v.as_u64().filter(|n| all.contains(n)) {
        return Ok(n);
    }
    let names: Vec<String> = all.iter().map(u64::to_string).collect();
    let (last, rest) = names.split_last().expect("app/texture-size.json has sizes");
    Err(format!(
        "Texture size must be {} or {last} px, not {v}",
        rest.join(", ")
    ))
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn only_the_listed_sizes() {
        for n in [128, 256, 512, 1024] {
            assert_eq!(check(&json!(n)), Ok(n));
        }
        assert_eq!(new_asset(), 512);
        assert!(check(&json!(new_asset())).is_ok());
        assert_eq!(
            check(&json!(300)).unwrap_err(),
            "Texture size must be 128, 256, 512 or 1024 px, not 300"
        );
        for v in [
            json!(2048),
            json!(0),
            json!(-512),
            json!(512.5),
            json!("512"),
            json!(true),
            json!([512]),
        ] {
            assert!(check(&v).is_err(), "{v}");
        }
    }
}
