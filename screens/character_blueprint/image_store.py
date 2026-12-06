"""Character blueprint image storage (files in character_blueprints/)."""

from screens.image_store import ImageStore

_store = ImageStore("character_blueprints")

save_image = _store.save_image
delete_image = _store.delete_image
absolute_path = _store.absolute_path
