from __future__ import annotations

from .dataset.events import DatasetCreated, DatasetDeleted, DatasetEvents, MetadataFieldDefined

__all__ = ["dataset_events"]


def dataset_events() -> DatasetEvents:
    from .document import documents
    from .index import index_versions
    from .retrieval import service as retrieval
    from .segment import segments

    bus = DatasetEvents()
    bus.subscribe(DatasetCreated, index_versions.on_dataset_created)
    bus.subscribe(DatasetDeleted, retrieval.on_dataset_deleted)
    bus.subscribe(DatasetDeleted, segments.on_dataset_deleted)
    bus.subscribe(DatasetDeleted, index_versions.on_dataset_deleted)
    bus.subscribe(DatasetDeleted, documents.on_dataset_deleted)
    bus.subscribe(MetadataFieldDefined, index_versions.on_field_defined)
    return bus
