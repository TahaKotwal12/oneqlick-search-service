from pydantic import BaseModel, Field
from typing import Optional, List, Literal
from uuid import UUID
from decimal import Decimal


class SearchRequest(BaseModel):
    """Request schema for unified search."""
    query: str = Field(..., min_length=1, description="Search query string")
    latitude: float = Field(..., ge=-90, le=90, description="User's latitude")
    longitude: float = Field(..., ge=-180, le=180, description="User's longitude")
    radius_km: float = Field(10.0, ge=0.1, le=50, description="Search radius in kilometers")
    limit: int = Field(30, ge=1, le=100, description="Maximum number of results to return")
    search_type: Literal['all', 'restaurants', 'dishes', 'categories'] = Field(
        'all', 
        description="Type of search: all, restaurants, dishes, or categories"
    )
    is_veg_only: Optional[bool] = Field(None, description="Filter for vegetarian items only")
    is_open: Optional[bool] = Field(None, description="Filter for currently open restaurants")
    sort_by: Literal['relevance', 'distance', 'rating', 'price_low', 'price_high'] = Field(
        'relevance',
        description="Sort by: relevance, distance, rating, price_low, price_high"
    )
    offset: int = Field(0, ge=0, description="Pagination offset")


class RestaurantSearchResult(BaseModel):
    """Restaurant search result schema."""
    id: UUID
    type: Literal['restaurant'] = 'restaurant'
    name: str
    description: Optional[str] = None
    image: Optional[str] = None
    rating: Decimal = Field(default=Decimal('0.0'))
    total_ratings: int = 0
    delivery_time: Optional[str] = None
    delivery_fee: Decimal = Field(default=Decimal('0.0'))
    min_order: Decimal = Field(default=Decimal('0.0'))
    cuisine_type: Optional[str] = None
    is_veg: bool = False
    is_pure_veg: bool = False
    distance: Optional[float] = None  # in kilometers
    is_open: bool = True
    status: str = 'active'

    class Config:
        from_attributes = True


class DishSearchResult(BaseModel):
    """Dish search result schema."""
    id: UUID
    type: Literal['dish'] = 'dish'
    name: str
    description: Optional[str] = None
    image: Optional[str] = None
    price: Decimal
    discount_price: Optional[Decimal] = None
    rating: Decimal = Field(default=Decimal('0.0'))
    total_ratings: int = 0
    restaurant_id: UUID
    restaurant_name: str
    restaurant_delivery_time: Optional[str] = None
    restaurant_delivery_fee: Decimal = Field(default=Decimal('0.0'))
    restaurant_min_order: Decimal = Field(default=Decimal('0.0'))
    restaurant_cuisine: Optional[str] = None
    is_veg: bool = True
    is_popular: bool = False
    distance: Optional[float] = None  # in kilometers
    status: str = 'available'

    class Config:
        from_attributes = True


class CategorySearchResult(BaseModel):
    """Category search result schema."""
    id: UUID
    type: Literal['category'] = 'category'
    name: str
    description: Optional[str] = None
    image: Optional[str] = None
    item_count: Optional[int] = None

    class Config:
        from_attributes = True


class UnifiedSearchResponse(BaseModel):
    """Response schema for unified search."""
    results: List[RestaurantSearchResult | DishSearchResult | CategorySearchResult]
    total_count: int
    restaurants_count: int = 0
    dishes_count: int = 0
    categories_count: int = 0
    has_more: bool
    query: str
    search_type: str

