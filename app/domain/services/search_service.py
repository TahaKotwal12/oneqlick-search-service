"""
Unified Search Service for OneQlick
Searches restaurants, dishes, and categories simultaneously with location-based filtering.
"""
from sqlalchemy.orm import Session
from sqlalchemy import func, or_, and_, case, text
from sqlalchemy.dialects.postgresql import UUID
from typing import List, Optional, Tuple
from decimal import Decimal
import math

from app.infra.db.postgres.models.restaurant import Restaurant
from app.infra.db.postgres.models.food_item import FoodItem
from app.infra.db.postgres.models.category import Category
from app.api.schemas.search_schemas import (
    RestaurantSearchResult,
    DishSearchResult,
    CategorySearchResult,
    UnifiedSearchResponse
)
from app.config.logger import get_logger

logger = get_logger(__name__)


class SearchService:
    """Service for unified search functionality."""

    @staticmethod
    def calculate_distance(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
        """
        Calculate distance between two points using Haversine formula.
        Returns distance in kilometers.
        """
        # Earth radius in kilometers
        R = 6371.0
        
        # Convert to radians
        lat1_rad = math.radians(lat1)
        lon1_rad = math.radians(lon1)
        lat2_rad = math.radians(lat2)
        lon2_rad = math.radians(lon2)
        
        # Haversine formula
        dlat = lat2_rad - lat1_rad
        dlon = lon2_rad - lon1_rad
        
        a = math.sin(dlat / 2)**2 + math.cos(lat1_rad) * math.cos(lat2_rad) * math.sin(dlon / 2)**2
        c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
        
        distance = R * c
        return round(distance, 2)

    @staticmethod
    def search_restaurants(
        db: Session,
        query: str,
        latitude: float,
        longitude: float,
        radius_km: float,
        limit: int,
        is_veg_only: Optional[bool] = None,
        is_open: Optional[bool] = None,
        sort_by: str = 'relevance'
    ) -> List[RestaurantSearchResult]:
        """Search restaurants by query and location."""
        try:
            # Build base query
            search_term = f"%{query.lower()}%"
            
            # Base filter
            filters = [
                Restaurant.status == 'active',
                or_(
                    func.lower(Restaurant.name).like(search_term),
                    func.lower(Restaurant.description).like(search_term),
                    func.lower(Restaurant.cuisine_type).like(search_term)
                )
            ]
            
            # Add veg filter
            if is_veg_only:
                filters.append(Restaurant.is_pure_veg == True)
            
            # Add open filter
            if is_open is not None:
                filters.append(Restaurant.is_open == is_open)
            
            # Calculate distance using PostgreSQL's point distance calculation
            # Using approximate distance calculation for better performance
            # For exact distance, we'll calculate in Python after fetching
            distance_expr = func.sqrt(
                func.pow((Restaurant.latitude - latitude) * 111.0, 2) +
                func.pow((Restaurant.longitude - longitude) * 111.0 * func.cos(func.radians(latitude)), 2)
            )
            
            # Apply radius filter (approximate)
            filters.append(distance_expr <= radius_km)
            
            # Build query
            query_obj = db.query(
                Restaurant,
                distance_expr.label('distance_approx')
            ).filter(and_(*filters))
            
            # Apply sorting
            if sort_by == 'distance':
                query_obj = query_obj.order_by(distance_expr.asc())
            elif sort_by == 'rating':
                query_obj = query_obj.order_by(Restaurant.rating.desc(), Restaurant.total_ratings.desc())
            elif sort_by == 'relevance':
                # Relevance: exact name match > name contains > description contains > cuisine match
                relevance = case(
                    (func.lower(Restaurant.name) == query.lower(), 4),
                    (func.lower(Restaurant.name).like(search_term), 3),
                    (func.lower(Restaurant.description).like(search_term), 2),
                    (func.lower(Restaurant.cuisine_type).like(search_term), 1),
                    else_=0
                )
                query_obj = query_obj.order_by(relevance.desc(), Restaurant.rating.desc(), distance_expr.asc())
            else:
                query_obj = query_obj.order_by(Restaurant.rating.desc())
            
            # Limit results
            query_obj = query_obj.limit(limit)
            
            # Execute query
            results = query_obj.all()
            
            # Convert to result objects
            restaurant_results = []
            for restaurant, dist_approx in results:
                # Calculate exact distance
                exact_distance = SearchService.calculate_distance(
                    float(restaurant.latitude),
                    float(restaurant.longitude),
                    latitude,
                    longitude
                )
                
                # Skip if outside radius
                if exact_distance > radius_km:
                    continue
                
                restaurant_results.append(
                    RestaurantSearchResult(
                        id=restaurant.restaurant_id,
                        type='restaurant',
                        name=restaurant.name,
                        description=restaurant.description,
                        image=restaurant.image,
                        rating=restaurant.rating or Decimal('0.0'),
                        total_ratings=restaurant.total_ratings or 0,
                        delivery_time=f"{restaurant.avg_delivery_time} min" if restaurant.avg_delivery_time else None,
                        delivery_fee=restaurant.delivery_fee or Decimal('0.0'),
                        min_order=restaurant.min_order_amount or Decimal('0.0'),
                        cuisine_type=restaurant.cuisine_type,
                        is_veg=restaurant.is_veg or False,
                        is_pure_veg=restaurant.is_pure_veg or False,
                        distance=exact_distance,
                        is_open=restaurant.is_open or False,
                        status=restaurant.status
                    )
                )
            
            return restaurant_results
            
        except Exception as e:
            logger.error(f"Error searching restaurants: {str(e)}")
            return []

    @staticmethod
    def search_dishes(
        db: Session,
        query: str,
        latitude: float,
        longitude: float,
        radius_km: float,
        limit: int,
        is_veg_only: Optional[bool] = None,
        is_open: Optional[bool] = None,
        sort_by: str = 'relevance'
    ) -> List[DishSearchResult]:
        """Search dishes by query and location (via restaurant)."""
        try:
            search_term = f"%{query.lower()}%"
            
            # Join with restaurant to get location and filter
            query_obj = db.query(
                FoodItem,
                Restaurant
            ).join(
                Restaurant,
                FoodItem.restaurant_id == Restaurant.restaurant_id
            ).filter(
                and_(
                    Restaurant.status == 'active',
                    FoodItem.status == 'available',
                    or_(
                        func.lower(FoodItem.name).like(search_term),
                        func.lower(FoodItem.description).like(search_term),
                        func.lower(FoodItem.ingredients).like(search_term)
                    )
                )
            )
            
            # Add veg filter
            if is_veg_only:
                query_obj = query_obj.filter(FoodItem.is_veg == True)
            
            # Add open filter
            if is_open is not None:
                query_obj = query_obj.filter(Restaurant.is_open == is_open)
            
            # Calculate approximate distance
            distance_expr = func.sqrt(
                func.pow((Restaurant.latitude - latitude) * 111.0, 2) +
                func.pow((Restaurant.longitude - longitude) * 111.0 * func.cos(func.radians(latitude)), 2)
            )
            
            # Apply radius filter
            query_obj = query_obj.filter(distance_expr <= radius_km)
            
            # Apply sorting
            if sort_by == 'distance':
                query_obj = query_obj.order_by(distance_expr.asc())
            elif sort_by == 'rating':
                query_obj = query_obj.order_by(FoodItem.rating.desc(), FoodItem.total_ratings.desc())
            elif sort_by == 'price_low':
                query_obj = query_obj.order_by(
                    case(
                        (FoodItem.discount_price.isnot(None), FoodItem.discount_price),
                        else_=FoodItem.price
                    ).asc()
                )
            elif sort_by == 'price_high':
                query_obj = query_obj.order_by(
                    case(
                        (FoodItem.discount_price.isnot(None), FoodItem.discount_price),
                        else_=FoodItem.price
                    ).desc()
                )
            elif sort_by == 'relevance':
                # Relevance: exact name match > name contains > description contains > ingredients match
                relevance = case(
                    (func.lower(FoodItem.name) == query.lower(), 4),
                    (func.lower(FoodItem.name).like(search_term), 3),
                    (func.lower(FoodItem.description).like(search_term), 2),
                    (func.lower(FoodItem.ingredients).like(search_term), 1),
                    else_=0
                )
                query_obj = query_obj.order_by(relevance.desc(), FoodItem.rating.desc(), distance_expr.asc())
            else:
                query_obj = query_obj.order_by(FoodItem.rating.desc())
            
            # Limit results
            query_obj = query_obj.limit(limit)
            
            # Execute query
            results = query_obj.all()
            
            # Convert to result objects
            dish_results = []
            for food_item, restaurant in results:
                # Calculate exact distance
                exact_distance = SearchService.calculate_distance(
                    float(restaurant.latitude),
                    float(restaurant.longitude),
                    latitude,
                    longitude
                )
                
                # Skip if outside radius
                if exact_distance > radius_km:
                    continue
                
                dish_results.append(
                    DishSearchResult(
                        id=food_item.food_item_id,
                        type='dish',
                        name=food_item.name,
                        description=food_item.description,
                        image=food_item.image,
                        price=food_item.price,
                        discount_price=food_item.discount_price,
                        rating=food_item.rating or Decimal('0.0'),
                        total_ratings=food_item.total_ratings or 0,
                        restaurant_id=restaurant.restaurant_id,
                        restaurant_name=restaurant.name,
                        restaurant_delivery_time=f"{restaurant.avg_delivery_time} min" if restaurant.avg_delivery_time else None,
                        restaurant_delivery_fee=restaurant.delivery_fee or Decimal('0.0'),
                        restaurant_min_order=restaurant.min_order_amount or Decimal('0.0'),
                        restaurant_cuisine=restaurant.cuisine_type,
                        is_veg=food_item.is_veg or False,
                        is_popular=food_item.is_popular or False,
                        distance=exact_distance,
                        status=food_item.status
                    )
                )
            
            return dish_results
            
        except Exception as e:
            logger.error(f"Error searching dishes: {str(e)}")
            return []

    @staticmethod
    def search_categories(
        db: Session,
        query: str,
        limit: int
    ) -> List[CategorySearchResult]:
        """Search categories by query."""
        try:
            search_term = f"%{query.lower()}%"
            
            query_obj = db.query(Category).filter(
                and_(
                    Category.is_active == True,
                    or_(
                        func.lower(Category.name).like(search_term),
                        func.lower(Category.description).like(search_term)
                    )
                )
            ).order_by(
                case(
                    (func.lower(Category.name) == query.lower(), 2),
                    (func.lower(Category.name).like(search_term), 1),
                    else_=0
                ).desc()
            ).limit(limit)
            
            results = query_obj.all()
            
            category_results = []
            for category in results:
                category_results.append(
                    CategorySearchResult(
                        id=category.category_id,
                        type='category',
                        name=category.name,
                        description=category.description,
                        image=category.image,
                        item_count=None  # Can be calculated if needed
                    )
                )
            
            return category_results
            
        except Exception as e:
            logger.error(f"Error searching categories: {str(e)}")
            return []

    @staticmethod
    def unified_search(
        db: Session,
        query: str,
        latitude: float,
        longitude: float,
        radius_km: float = 10.0,
        limit: int = 30,
        search_type: str = 'all',
        is_veg_only: Optional[bool] = None,
        is_open: Optional[bool] = None,
        sort_by: str = 'relevance',
        offset: int = 0
    ) -> UnifiedSearchResponse:
        """
        Unified search that searches restaurants, dishes, and categories simultaneously.
        """
        all_results = []
        restaurants_count = 0
        dishes_count = 0
        categories_count = 0
        
        # Calculate per-type limits
        if search_type == 'all':
            # Distribute limit across types
            restaurant_limit = limit // 2
            dish_limit = limit // 2
            category_limit = min(5, limit // 6)  # Limit categories to 5
        elif search_type == 'restaurants':
            restaurant_limit = limit
            dish_limit = 0
            category_limit = 0
        elif search_type == 'dishes':
            restaurant_limit = 0
            dish_limit = limit
            category_limit = 0
        elif search_type == 'categories':
            restaurant_limit = 0
            dish_limit = 0
            category_limit = limit
        else:
            restaurant_limit = limit // 2
            dish_limit = limit // 2
            category_limit = 0
        
        # Search restaurants
        if restaurant_limit > 0:
            restaurant_results = SearchService.search_restaurants(
                db=db,
                query=query,
                latitude=latitude,
                longitude=longitude,
                radius_km=radius_km,
                limit=restaurant_limit,
                is_veg_only=is_veg_only,
                is_open=is_open,
                sort_by=sort_by
            )
            all_results.extend(restaurant_results)
            restaurants_count = len(restaurant_results)
        
        # Search dishes
        if dish_limit > 0:
            dish_results = SearchService.search_dishes(
                db=db,
                query=query,
                latitude=latitude,
                longitude=longitude,
                radius_km=radius_km,
                limit=dish_limit,
                is_veg_only=is_veg_only,
                is_open=is_open,
                sort_by=sort_by
            )
            all_results.extend(dish_results)
            dishes_count = len(dish_results)
        
        # Search categories
        if category_limit > 0:
            category_results = SearchService.search_categories(
                db=db,
                query=query,
                limit=category_limit
            )
            all_results.extend(category_results)
            categories_count = len(category_results)
        
        # Apply offset and final limit
        total_count = len(all_results)
        paginated_results = all_results[offset:offset + limit]
        has_more = (offset + len(paginated_results)) < total_count
        
        return UnifiedSearchResponse(
            results=paginated_results,
            total_count=total_count,
            restaurants_count=restaurants_count,
            dishes_count=dishes_count,
            categories_count=categories_count,
            has_more=has_more,
            query=query,
            search_type=search_type
        )

