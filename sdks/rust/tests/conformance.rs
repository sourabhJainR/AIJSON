use aijson::{decode_event_stream, encode_event_stream, validate_events, AIEvent, Actor};
use serde_json::Value;

#[test]
fn event_stream_round_trip() {
    let event = AIEvent { kind:"message".into(), id:Some("e1".into()), timestamp:None,
        actor:Some(Actor { kind:"user".into(), id:None, name:None }),
        conversation_id:None, turn_id:None, parent_event_id:None, sequence:Some(0),
        channel:None, content:vec![], tool:None, status:None, usage:None,
        extensions:serde_json::Map::new() };
    let stream = encode_event_stream(&[event.clone()]).unwrap();
    assert_eq!(decode_event_stream(&stream).unwrap(), vec![event.clone()]);
    validate_events(&[event], false).unwrap();
}

#[test]
fn shared_event_conformance_vectors() {
    let raw = include_str!("../../../conformance/vectors/events.json");
    let suite: Value = serde_json::from_str(raw).unwrap();
    for vector in suite["vectors"].as_array().unwrap() {
        let valid = vector["valid"].as_bool().unwrap();
        let parsed = serde_json::from_value::<AIEvent>(vector["event"].clone());
        let accepted = parsed.and_then(|event| event.validate().map_err(serde::de::Error::custom)).is_ok();
        assert_eq!(accepted, valid, "vector {}", vector["name"]);
    }
}
