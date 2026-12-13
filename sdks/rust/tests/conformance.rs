use aijson::{decode_event_stream, encode_event_stream, validate_events, AIEvent, Actor};
use serde_json::json;

#[test]
fn event_stream_round_trip() {
    let event = AIEvent { kind:"message".into(), id:Some("e1".into()), timestamp:None,
        actor:Some(Actor { kind:"user".into(), id:None, name:None }),
        conversation_id:None, turn_id:None, parent_event_id:None, sequence:Some(0),
        channel:None, content:vec![], tool:None, status:None, usage:None,
        extensions:serde_json::Map::new() };
    let stream = encode_event_stream(&[event.clone()]).unwrap();
    assert_eq!(decode_event_stream(&stream).unwrap(), vec![event]);
    validate_events(&[event], false).unwrap();
    let _ = json!({"vectors":"conformance/vectors/events.json"});
}
