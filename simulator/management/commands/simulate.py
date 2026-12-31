import uuid

from django.core.management.base import BaseCommand

from assistant.service import handle_inbound
from messaging.adapters import InternalAdapter


class Command(BaseCommand):
    help = "Talk to the farm assistant in the terminal."

    def add_arguments(self, parser):
        parser.add_argument("--phone", default="5595991000001")

    def handle(self, *args, **options):
        phone = options["phone"]
        self.stdout.write("Simulador local. Digite a mensagem. Linha vazia encerra.")
        self.stdout.write(f"Telefone: {phone}")
        while True:
            try:
                text = input("> ").strip()
            except EOFError:
                break
            if not text:
                break
            reply = handle_inbound(
                InternalAdapter.parse(
                    {
                        "external_id": str(uuid.uuid4()),
                        "from_phone": phone,
                        "text": text,
                    }
                )
            )
            self.stdout.write(reply)
