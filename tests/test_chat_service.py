from models.chat import Role
from services.chat_service import ChatService
from tests.conftest import FakeLLMClient
from utils.exceptions import InputTooLong, ProviderUnavailable


def test_send_message_appends_user_and_assistant_turns(settings, store):
    client = FakeLLMClient(reply="hello there")
    service = ChatService(llm_client=client, store=store, settings=settings)

    reply = service.send_message("hi")

    state = store.load()
    assert [m.role for m in state.messages] == [Role.USER, Role.ASSISTANT]
    assert state.messages[0].content == "hi"
    assert reply.content == "hello there"


def test_send_message_falls_back_on_provider_error(settings, store):
    client = FakeLLMClient(raise_error=ProviderUnavailable("boom"))
    service = ChatService(llm_client=client, store=store, settings=settings)

    reply = service.send_message("hi")

    assert "couldn't reach" in reply.content.lower()
    # the failed turn is still recorded, with a safe fallback reply
    assert store.load().messages[-1].content == reply.content


def test_send_message_rejects_input_over_the_limit(settings, store):
    client = FakeLLMClient()
    service = ChatService(llm_client=client, store=store, settings=settings)

    too_long = "x" * (settings.max_input_chars + 1)
    try:
        service.send_message(too_long)
        raised = False
    except InputTooLong:
        raised = True

    assert raised
    # nothing was persisted for the rejected turn
    assert store.load().messages == []


def test_send_message_stream_yields_chunks_and_saves_final_reply(settings, store):
    client = FakeLLMClient(reply="one two three")
    service = ChatService(llm_client=client, store=store, settings=settings)

    chunks = list(service.send_message_stream("hi"))

    assert "".join(chunks).strip() == "one two three"
    state = store.load()
    assert state.messages[-1].role == Role.ASSISTANT
    assert state.messages[-1].content.strip() == "one two three"


def test_send_message_attaches_token_usage(settings, store):
    usage = {"input_tokens": 10, "output_tokens": 5, "total_tokens": 15}
    client = FakeLLMClient(reply="hi", usage=usage)
    service = ChatService(llm_client=client, store=store, settings=settings)

    reply = service.send_message("hi")

    assert reply.usage == usage
    assert store.load().messages[-1].usage == usage


def test_send_message_stream_attaches_token_usage(settings, store):
    usage = {"input_tokens": 3, "output_tokens": 2, "total_tokens": 5}
    client = FakeLLMClient(reply="hi there", usage=usage)
    service = ChatService(llm_client=client, store=store, settings=settings)

    list(service.send_message_stream("hi"))

    assert store.load().messages[-1].usage == usage


def test_history_is_trimmed_to_max_turns(settings, store):
    settings.max_history_turns = 2
    client = FakeLLMClient(reply="ok")
    service = ChatService(llm_client=client, store=store, settings=settings)

    for i in range(5):
        service.send_message(f"turn {i}")

    # provider_input = [system, *truncate_history(...)] — trimmed to the last 2 messages
    last_call = client.received_inputs[-1]
    assert len(last_call) == 1 + settings.max_history_turns
