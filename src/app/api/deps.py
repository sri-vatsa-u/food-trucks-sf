"""FastAPI dependency providers. The composition root puts the wired objects on `app.state`."""

from typing import Annotated

from fastapi import Depends, Request

from app.application.event_handlers import MetaRecorder
from app.application.ports import FoodTruckRepository
from app.application.use_cases import FindNearbyTrucks, GetTruckById, SummarizeNearbyFoodTypes
from app.config import Settings
from app.domain.services import FoodCategoryClassifier


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_find_nearby_trucks(request: Request) -> FindNearbyTrucks:
    return request.app.state.find_nearby_trucks


def get_summarize_food_types(request: Request) -> SummarizeNearbyFoodTypes:
    return request.app.state.summarize_food_types


def get_truck_by_id(request: Request) -> GetTruckById:
    return request.app.state.get_truck_by_id


def get_meta_recorder(request: Request) -> MetaRecorder:
    return request.app.state.meta_recorder


def get_repository(request: Request) -> FoodTruckRepository:
    return request.app.state.repository


def get_classifier(request: Request) -> FoodCategoryClassifier:
    return request.app.state.classifier


SettingsDep = Annotated[Settings, Depends(get_settings)]
FindNearbyTrucksDep = Annotated[FindNearbyTrucks, Depends(get_find_nearby_trucks)]
SummarizeFoodTypesDep = Annotated[SummarizeNearbyFoodTypes, Depends(get_summarize_food_types)]
GetTruckByIdDep = Annotated[GetTruckById, Depends(get_truck_by_id)]
MetaRecorderDep = Annotated[MetaRecorder, Depends(get_meta_recorder)]
RepositoryDep = Annotated[FoodTruckRepository, Depends(get_repository)]
ClassifierDep = Annotated[FoodCategoryClassifier, Depends(get_classifier)]
