use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};
use std::collections::HashSet;

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
pub struct Actor { #[serde(rename="type")] pub kind: String, #[serde(skip_serializing_if="Option::is_none")] pub id: Option<String>, #[serde(skip_serializing_if="Option::is_none")] pub name: Option<String> }
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
pub struct ContentPart { #[serde(rename="type")] pub kind: String, #[serde(flatten)] pub fields: Map<String, Value> }
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
pub struct Tool { pub name: String, #[serde(skip_serializing_if="Option::is_none")] pub call_id: Option<String>, #[serde(flatten)] pub extra: Map<String, Value> }
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
pub struct AIEvent {
    #[serde(rename="type")] pub kind: String,
    #[serde(skip_serializing_if="Option::is_none")] pub id: Option<String>,
    #[serde(skip_serializing_if="Option::is_none")] pub timestamp: Option<String>,
    #[serde(skip_serializing_if="Option::is_none")] pub actor: Option<Actor>,
    #[serde(skip_serializing_if="Option::is_none")] pub conversation_id: Option<String>,
    #[serde(skip_serializing_if="Option::is_none")] pub turn_id: Option<String>,
    #[serde(skip_serializing_if="Option::is_none")] pub parent_event_id: Option<String>,
    #[serde(skip_serializing_if="Option::is_none")] pub sequence: Option<u64>,
    #[serde(skip_serializing_if="Option::is_none")] pub channel: Option<String>,
    #[serde(default, skip_serializing_if="Vec::is_empty")] pub content: Vec<ContentPart>,
    #[serde(skip_serializing_if="Option::is_none")] pub tool: Option<Tool>,
    #[serde(skip_serializing_if="Option::is_none")] pub status: Option<String>,
    #[serde(skip_serializing_if="Option::is_none")] pub usage: Option<Value>,
    #[serde(default, skip_serializing_if="Map::is_empty")] pub extensions: Map<String, Value>,
}
impl AIEvent {
    pub fn validate(&self) -> Result<(), String> {
        if self.kind.trim().is_empty() { return Err("event.type must be non-empty".into()); }
        if self.kind == "tool_call" && self.tool.is_none() { return Err("tool_call requires tool".into()); }
        if self.kind == "tool_result" && self.tool.as_ref().and_then(|t| t.call_id.as_ref()).is_none() { return Err("tool_result requires tool.call_id".into()); }
        Ok(())
    }
}
pub fn validate_events(events: &[AIEvent], require_tool_pairs: bool) -> Result<(), String> {
    let mut ids = HashSet::new(); let mut calls = HashSet::new();
    for event in events {
        event.validate()?;
        if let Some(id) = &event.id { if !ids.insert(id) { return Err(format!("duplicate event id: {id}")); } }
        if let Some(tool) = &event.tool {
            if let Some(call_id) = &tool.call_id {
                if event.kind == "tool_call" && !calls.insert(call_id.clone()) { return Err(format!("duplicate tool call id: {call_id}")); }
                if event.kind == "tool_result" && !calls.remove(call_id) { return Err(format!("tool result has no preceding call: {call_id}")); }
            }
        }
    }
    if require_tool_pairs && !calls.is_empty() { return Err("tool calls missing results".into()); }
    Ok(())
}
pub fn encode_event_stream(events: &[AIEvent]) -> Result<String, String> {
    validate_events(events, false)?;
    let mut lines = vec![r#"{"$aijson":"1.0","kind":"document"}"#.to_string()];
    for event in events {
        let mut row = Map::new(); row.insert("$aijson".into(), Value::String("1.0".into()));
        row.insert("kind".into(), Value::String("record".into()));
        if let Some(id) = &event.id { row.insert("id".into(), Value::String(id.clone())); }
        row.insert("event".into(), serde_json::to_value(event).map_err(|e| e.to_string())?);
        row.insert("data".into(), Value::Object(Map::new()));
        lines.push(serde_json::to_string(&Value::Object(row)).map_err(|e| e.to_string())?);
    }
    lines.push(format!(r#"{{"$aijson":"1.0","kind":"footer","count":{}}}"#, events.len()));
    Ok(lines.join("\n") + "\n")
}
pub fn decode_event_stream(input: &str) -> Result<Vec<AIEvent>, String> {
    let mut lines = input.lines().filter(|line| !line.trim().is_empty());
    let header: Value = serde_json::from_str(lines.next().ok_or("empty stream")?).map_err(|e| e.to_string())?;
    if header.get("$aijson") != Some(&Value::String("1.0".into())) || header.get("kind") != Some(&Value::String("document".into())) { return Err("missing AIJSON 1.0 document header".into()); }
    let mut events = Vec::new();
    for line in lines {
        let row: Value = serde_json::from_str(line).map_err(|e| e.to_string())?;
        if row.get("kind") == Some(&Value::String("footer".into())) { break; }
        if row.get("kind") == Some(&Value::String("record".into())) {
            let event: AIEvent = serde_json::from_value(row.get("event").cloned().ok_or("record missing event")?).map_err(|e| e.to_string())?;
            events.push(event);
        }
    }
    validate_events(&events, false)?;
    Ok(events)
}


/// Validate the shared AIJSON 1.0 workbook envelope and its sparse cell coordinates.
pub fn validate_workbook_json(input: &str) -> Result<(), String> {
    let root: Value = serde_json::from_str(input).map_err(|e| e.to_string())?;
    if root.get("$aijson") != Some(&Value::String("1.0".into()))
        || root.get("kind") != Some(&Value::String("workbook".into())) {
        return Err("expected AIJSON 1.0 workbook envelope".into());
    }
    let data = root.get("workbook").and_then(Value::as_object)
        .ok_or("workbook must be an object")?;
    if let Some(version) = data.get("version") {
        if version.as_str() != Some("1.0") {
            return Err("workbook.version must be the string \"1.0\"".into());
        }
    }
    if let Some(date_system) = data.get("date_system").and_then(Value::as_str) {
        if date_system != "1900" && date_system != "1904" {
            return Err("invalid workbook date_system".into());
        }
    }
    let sheets = data.get("sheets").and_then(Value::as_array)
        .ok_or("workbook.sheets must be an array")?;
    let mut ids = HashSet::new();
    let mut names = HashSet::new();
    for sheet in sheets {
        let id = sheet.get("id").and_then(Value::as_str).filter(|s| !s.trim().is_empty())
            .ok_or("sheet.id must be non-empty")?;
        let name = sheet.get("name").and_then(Value::as_str).filter(|s| !s.is_empty())
            .ok_or("sheet.name must be non-empty")?;
        if name.chars().count() > 31 || name.chars().any(|c| "[]:*?/\\".contains(c)) {
            return Err(format!("invalid worksheet name: {name}"));
        }
        if !ids.insert(id.to_string()) || !names.insert(name.to_lowercase()) {
            return Err("worksheet IDs and names must be unique".into());
        }
        if let Some(visibility) = sheet.get("visibility").and_then(Value::as_str) {
            if !["visible", "hidden", "very_hidden"].contains(&visibility) {
                return Err("invalid sheet visibility".into());
            }
        }
        let cells = sheet.get("cells").and_then(Value::as_array);
        let mut addresses = HashSet::new();
        if let Some(cells) = cells {
            for cell in cells {
                let address = cell.get("address").and_then(Value::as_str)
                    .ok_or("cell.address must be a string")?;
                let normalized = normalize_a1(address)?;
                if !addresses.insert(normalized) {
                    return Err("duplicate cell address".into());
                }
                if let Some(value) = cell.get("value") {
                    if !value.is_object() || value.get("type").and_then(Value::as_str).is_none() {
                        return Err("cell.value must be a typed value object".into());
                    }
                }
                if let Some(formula) = cell.get("formula") {
                    if formula.get("expression").and_then(Value::as_str)
                        .filter(|s| !s.is_empty()).is_none() {
                        return Err("formula.expression must be non-empty".into());
                    }
                }
            }
        } else if sheet.get("cells").is_some() {
            return Err("sheet.cells must be an array".into());
        }
    }
    Ok(())
}

fn normalize_a1(address: &str) -> Result<String, String> {
    let chars: Vec<char> = address.chars().collect();
    let mut i = 0;
    if chars.get(i) == Some(&'$') { i += 1; }
    let start = i;
    while i < chars.len() && chars[i].is_ascii_alphabetic() { i += 1; }
    if i == start || i - start > 3 { return Err("invalid A1 cell address".into()); }
    let column: String = chars[start..i].iter().collect::<String>().to_uppercase();
    if chars.get(i) == Some(&'$') { i += 1; }
    let row_start = i;
    while i < chars.len() && chars[i].is_ascii_digit() { i += 1; }
    if i == row_start || i != chars.len() { return Err("invalid A1 cell address".into()); }
    let row: String = chars[row_start..i].iter().collect();
    if row.starts_with('0') { return Err("invalid A1 cell address".into()); }
    let mut col_num: u32 = 0;
    for ch in column.chars() { col_num = col_num * 26 + (ch as u32 - 'A' as u32 + 1); }
    let row_num: u32 = row.parse().map_err(|_| "invalid A1 cell address")?;
    if col_num > 16384 || row_num == 0 || row_num > 1048576 {
        return Err("cell address exceeds Excel worksheet limits".into());
    }
    Ok(format!("{column}{row_num}"))
}

#[cfg(test)]
mod workbook_conformance_tests {
    use super::validate_workbook_json;

    #[test]
    fn shared_workbook_vectors() {
        let suite: serde_json::Value = serde_json::from_str(include_str!("../../../conformance/vectors/workbook.json")).unwrap();
        for vector in suite["vectors"].as_array().unwrap() {
            let payload = vector["workbook"].to_string();
            let result = validate_workbook_json(&payload);
            assert_eq!(result.is_ok(), vector["valid"].as_bool().unwrap(), "{}", vector["name"]);
        }
    }
}

#[cfg(test)]
mod workbook_patch_conformance_tests {
    use super::validate_workbook_patch_json;
    #[test]
    fn shared_patch_vectors() {
        let suite: serde_json::Value = serde_json::from_str(include_str!("../../../conformance/vectors/workbook_patches.json")).unwrap();
        for vector in suite["vectors"].as_array().unwrap() {
            let payload = vector["patch"].to_string();
            let result = validate_workbook_patch_json(&payload);
            assert_eq!(result.is_ok(), vector["valid"].as_bool().unwrap(), "{}", vector["name"]);
        }
    }
}
