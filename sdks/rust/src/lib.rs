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
