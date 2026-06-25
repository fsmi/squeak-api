import datetime
import uuid

import pytest

from squeak_api import database
from squeak_api.database import (deposit_lecture, deposits, document_examiner,
                                 document_lecture, documents, examiners,
                                 faculties, lectures, order_document, orders)
from squeak_api.error import DataKind
from squeak_api.order import OrderState
from squeak_api.permission import Permission
from tests.test_db import (create_deposit, create_document, create_examiner,
                           create_lecture, create_order, setup_db)

from .schematest import schema
from .utils.auth import context_with_permissions

DOCUMENT_0 = uuid.uuid4()
DOCUMENT_1 = uuid.uuid4()
FACULTY_0 = uuid.uuid4()
FACULTY_1 = uuid.uuid4()
LECTURE_0 = uuid.uuid4()
LECTURE_1 = uuid.uuid4()
EXAMINER_0 = uuid.uuid4()
EXAMINER_1 = uuid.uuid4()
ORDER_0 = uuid.uuid4()
ORDER_1 = uuid.uuid4()
ORDER_2 = uuid.uuid4()
DEPOSIT_0 = uuid.uuid4()

_all_permissions = [p for p in Permission.__members__.values()]


def _context():
    return context_with_permissions(_all_permissions)


@pytest.fixture(scope="module", autouse=True)
@setup_db(dbname="test_orders")
def setup_data():
    with database.connect() as con:
        con.commit()


@pytest.mark.asyncio
async def test_information_banner():

    createMutation1 = f"""
        mutation CreateInformationBanner {{
            createInformationBanner(
                startTime: "2026-06-11T08:32:42.907424+00:00"
                type: INFO
                texts: [
                {{ languageCode: "de", title: "Hallo Welt 1" }}
                {{ languageCode: "en", title: "Heyho englisch 1" }}
                ]
                endTime: "2026-06-11T09:32:42.907424+00:00"
            ) {{
                ... on InformationBanner {{
                creationTime
                endTime
                id
                type
                visibleAfter
                startTime
                texts {{
                    languageCode
                    title
                }}
                }}
            }}
        }}
    """
    createMutation2 = f"""
        mutation CreateInformationBanner {{
            createInformationBanner(
                startTime: "{datetime.datetime.now(datetime.UTC)}"
                type: ALERT
                texts: [
                {{ languageCode: "de", title: "Hallo Welt 2" }}
                {{ languageCode: "en", title: "Heyho englisch 2" }}
                ]
            ) {{
                ... on InformationBanner {{
                creationTime
                endTime
                id
                type
                visibleAfter
                startTime
                texts {{
                    languageCode
                    title
                }}
                }}
            }}
        }}
    """

    createMutation3 = f"""
        mutation CreateInformationBanner {{
            createInformationBanner(
                startTime: "{datetime.datetime.now(datetime.UTC) - datetime.timedelta(hours=1)}"
                type: MAINTENANCE
                texts: [
                {{ languageCode: "de", title: "Hallo Welt 3" }}
                {{ languageCode: "en", title: "Heyho englisch 3" }}
                ]
                endTime: "{datetime.datetime.now(datetime.UTC) + datetime.timedelta(days=10)}"
            ) {{
                ... on InformationBanner {{
                creationTime
                endTime
                id
                type
                visibleAfter
                startTime
                texts {{
                    languageCode
                    title
                }}
                }}
            }}
        }}
    """
    banner1 = (await schema.execute(createMutation1, context_value=_context())).data['createInformationBanner']
    banner2 = (await schema.execute(createMutation2, context_value=_context())).data['createInformationBanner']
    banner3 = (await schema.execute(createMutation3, context_value=_context())).data['createInformationBanner']

    assert banner1['startTime'] == "2026-06-11T08:32:42.907424+00:00"
    assert banner1['endTime'] == "2026-06-11T09:32:42.907424+00:00"
    assert banner2['endTime'] == None
    assert datetime.datetime.fromisoformat(banner3['endTime']) - datetime.datetime.fromisoformat(banner3['startTime']), datetime.timedelta(days=10)

    assert len(banner1['texts']) == 2
    assert len(banner2['texts']) == 2
    assert len(banner3['texts']) == 2

    assert banner1['texts'][0]['languageCode'] == "en"
    assert banner2['texts'][0]['languageCode'] == "en"
    assert banner3['texts'][0]['languageCode'] == "en"

    assert banner1['texts'][1]['languageCode'] == "de"
    assert banner2['texts'][1]['languageCode'] == "de"
    assert banner3['texts'][1]['languageCode'] == "de"

    assert banner1['texts'][0]['title'] == "Heyho englisch 1"
    assert banner2['texts'][0]['title'] == "Heyho englisch 2"
    assert banner3['texts'][0]['title'] == "Heyho englisch 3"

    assert banner1['texts'][1]['title'] == "Hallo Welt 1"
    assert banner2['texts'][1]['title'] == "Hallo Welt 2"
    assert banner3['texts'][1]['title'] == "Hallo Welt 3"

    assert banner1['type'] == "INFO"
    assert banner2['type'] == "ALERT"
    assert banner3['type'] == "MAINTENANCE"

    assert banner1['visibleAfter'] == None
    assert banner2['visibleAfter'] == None
    assert banner3['visibleAfter'] == None

    queryActive = """
        query activeInformationBanners {
            activeInformationBanners {
                creationTime
                endTime
                id
                type
                visibleAfter
                startTime
                texts {
                languageCode
                text
                }
            }
        }
    """
    active1 = (await schema.execute(queryActive, context_value=_context())).data['activeInformationBanners']
    assert len(active1) == 2
    assert active1[0]['id'] == banner2['id']
    assert active1[1]['id'] == banner3['id']

    queryFilter1 = f"""
        query Texts {{
            allInformationBanners(filters: []) {{
                totalAvailable
                results {{
                texts {{
                    languageCode
                    title
                }}
                creationTime
                endTime
                id
                startTime
                type
                visibleAfter
                }}
            }}
        }}
    """
    filter1 = (await schema.execute(queryFilter1, context_value=_context())).data['allInformationBanners']

    assert len(filter1['results']) == 3
    assert filter1['totalAvailable'] == 3

    filter1 = filter1['results']

    assert filter1[0]['id'] == banner2['id']
    assert filter1[1]['id'] == banner3['id']
    assert filter1[2]['id'] == banner1['id']

    queryFilter2 = f"""
        query Texts {{
            allInformationBanners(filters: [{{ startsBefore: "{banner1['endTime']}" }}]) {{
                totalAvailable
                results {{
                texts {{
                    languageCode
                    title
                }}
                creationTime
                endTime
                id
                startTime
                type
                visibleAfter
                }}
            }}
        }}
    """
    filter2 = (await schema.execute(queryFilter2, context_value=_context())).data['allInformationBanners']
    assert len(filter2['results']) == 1
    assert filter2['totalAvailable'] == 1

    filter2 = filter2['results']

    assert filter2[0]['id'] ==banner1['id']

    queryFilter3 = f"""
        query Texts {{
            allInformationBanners(filters: [{{ endsAfter: "{banner1['endTime']}" }}, {{ startsBefore: "{banner3['endTime']}" }}]) {{
                totalAvailable
                results {{
                texts {{
                    languageCode
                    title
                }}
                creationTime
                endTime
                id
                type
                visibleAfter
                startTime
                }}
            }}
        }}
    """
    filter3 = (await schema.execute(queryFilter3, context_value=_context())).data['allInformationBanners']
    assert len(filter3['results']) == 2
    assert filter3['totalAvailable'] == 2

    filter3 = filter3['results']

    assert filter3[0]['id'] == banner3['id']
    assert filter3[1]['id'] == banner1['id']

    mutationDelete1 = f"""
        mutation DeleteInformationBanner {{
            deleteInformationBanner(id: "{banner1['id']}") {{
                ... on InformationBanner {{
                    id
                    endTime
                    creationTime
                    startTime
                    type
                    visibleAfter
                    texts {{
                        languageCode
                        title
                    }}
                }}
            }}
        }}
    """
    delete1 = (await schema.execute(mutationDelete1, context_value=_context())).data['deleteInformationBanner']

    assert delete1['startTime'] == "2026-06-11T08:32:42.907424+00:00"
    assert delete1['endTime'] == "2026-06-11T09:32:42.907424+00:00"

    assert len(delete1['texts']), 2
    assert delete1['texts'][0]['languageCode'] == "en"
    assert delete1['texts'][1]['languageCode'] == "de"
    assert delete1['texts'][0]['title'] == "Heyho englisch 1"
    assert delete1['texts'][1]['title'] == "Hallo Welt 1"

    active2 = (await schema.execute(queryActive, context_value=_context())).data['activeInformationBanners']
    assert len(active2), 2
    assert active1[0]['id'] == banner2['id']
    assert active1[1]['id'] == banner3['id']

    filter4 = (await schema.execute(queryFilter2, context_value=_context())).data['allInformationBanners']
    assert filter4['totalAvailable'] == 0
    assert len(filter4['results']) == 0

    filter5 = (await schema.execute(queryFilter3, context_value=_context())).data['allInformationBanners']
    assert filter5['totalAvailable'] == 1
    assert len(filter5['results']) == 1

    filter5 = filter5['results']
    assert filter5[0]['id'] == banner3['id']

    active2= (await schema.execute(queryActive, context_value=_context())).data['activeInformationBanners']
    assert len(active2) == 2
    assert active2[0]['id'] == banner2['id']
    assert active2[1]['id'] == banner3['id']

    mutationUpdate3 = f"""
        mutation UpdateInformationBanner {{
            updateInformationBanner(
                id: "{banner3['id']}", 
                type: ALERT, 
                texts: [
                    {{ languageCode: "de", title: "Hallo Welt 33" }}
                    {{ languageCode: "en", title: "Heyho englisch 33" }}
                ], 
                startTime: "2026-06-11T07:32:42.907424+00:00"
                endTime: null
                visibleAfter: "2026-06-11T04:32:42.907424+00:00"
            ) {{
                ... on InformationBanner {{
                    id
                    creationTime
                    startTime
                    endTime
                    visibleAfter
                    type
                    texts {{
                        languageCode
                        text
                        title
                    }}
                }}
                ... on InvalidIdError {{
                    errorCode
                    msg
                    dataKind
                    invalidId
                }}
                ... on GeneralError {{
                    errorCode
                    msg
                }}
            }}
        }}
    """
    banner3 = (await schema.execute(mutationUpdate3, context_value=_context())).data['updateInformationBanner']
    print(banner3)
    assert banner3['startTime'] == "2026-06-11T07:32:42.907424+00:00"
    assert banner3['endTime'] == None
    assert banner3['visibleAfter'] == "2026-06-11T04:32:42.907424+00:00"

    assert len(banner3['texts']) == 2

    assert banner1['texts'][0]['languageCode'] == "en"
    assert banner2['texts'][0]['languageCode'] == "en"
    assert banner3['texts'][0]['languageCode'] == "en"

    assert banner1['texts'][1]['languageCode'] == "de"
    assert banner2['texts'][1]['languageCode'] == "de"
    assert banner3['texts'][1]['languageCode'] == "de"

    assert banner3['texts'][0]['title'] == "Heyho englisch 33"
    assert banner3['texts'][1]['title'] == "Hallo Welt 33"

    assert banner3['type'] == "ALERT"

    mutationDelete3 = f"""
        mutation DeleteInformationBanner {{
            deleteInformationBanner(id: "{banner3['id']}") {{
                ... on InformationBanner {{
                    id
                    endTime
                    creationTime
                    startTime
                    type
                    visibleAfter
                    texts {{
                        languageCode
                        title
                    }}
                }}
                ... on InvalidIdError {{
                    invalidId
                    msg
                    errorCode
                    dataKind
                }}
            }}
        }}
    """
    delete3 = (await schema.execute(mutationDelete3, context_value=_context())).data['deleteInformationBanner']
    assert delete3['startTime'] == banner3['startTime']
    assert delete3['endTime'] == banner3['endTime']

    assert len(delete3['texts']), 2
    assert delete3['texts'][0]['languageCode'] == "en"
    assert delete3['texts'][1]['languageCode'] == "de"
    assert delete3['texts'][0]['title'] == "Heyho englisch 33"
    assert delete3['texts'][1]['title'] == "Hallo Welt 33"

    active3 = (await schema.execute(queryActive, context_value=_context())).data['activeInformationBanners']
    assert len(active3) == 1
    assert active3[0]['id'] == banner2['id']

    deleteDuplicate3 = (await schema.execute(mutationDelete3, context_value=_context())).data
    assert deleteDuplicate3['deleteInformationBanner']['invalidId'] == banner3['id']

    return banner3
