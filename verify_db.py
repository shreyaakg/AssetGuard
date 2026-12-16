from app import create_app, db
from app.models.sensor import SensorReading
from app.models.asset import Asset
from app.models.alert import Alert
from app.models.prediction import Prediction
from app.models.work_order import WorkOrder
from app.models.maintenance import MaintenanceSchedule

app = create_app('development')
with app.app_context():
    # Sensor Readings page query
    readings = SensorReading.query.order_by(SensorReading.timestamp.desc()).paginate(page=1, per_page=20, error_out=False)
    print(f"sensor_readings query OK, total={readings.total}")

    assets = Asset.query.order_by(Asset.asset_name).all()
    print(f"assets query OK, count={len(assets)}")

    # Test insert/read of new columns
    r = SensorReading(
        asset_id=assets[0].id,
        temperature=22.5,
        power_consumption=18.5,
        operating_hours=1200,
        data_source='manual',
        condition='normal'
    )
    db.session.add(r)
    db.session.commit()
    fetched = SensorReading.query.filter_by(asset_id=assets[0].id).first()
    assert fetched.power_consumption == 18.5, "power_consumption mismatch"
    assert fetched.operating_hours == 1200, "operating_hours mismatch"
    assert fetched.data_source == 'manual', "data_source mismatch"
    assert fetched.condition == 'normal', "condition mismatch"
    db.session.delete(fetched)
    db.session.commit()
    print("New column read/write OK")

    # Other page queries
    Alert.query.all()
    print("alerts query OK")
    Prediction.query.all()
    print("predictions query OK")
    WorkOrder.query.all()
    print("work_orders query OK")
    MaintenanceSchedule.query.all()
    print("maintenance_schedules query OK")

    print("\nAll development database page queries verified successfully.")
