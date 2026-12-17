// ПОРОЖДЁННЫЙ ФАЙЛ. Не править руками.
// Источник: docs/api/openapi.yaml · Пересоздать: npm run schemas
export const definitions = {
  "AccessToken": {
    "type": "object",
    "required": [
      "access_token",
      "token_type",
      "expires_in"
    ],
    "properties": {
      "access_token": {
        "type": "string"
      },
      "token_type": {
        "type": "string",
        "enum": [
          "bearer"
        ]
      },
      "expires_in": {
        "type": "integer",
        "description": "Секунд до истечения; 900 — 15 минут",
        "maximum": 900
      }
    }
  },
  "Booking": {
    "type": "object",
    "required": [
      "id",
      "host_id",
      "owner_id",
      "pet",
      "check_in",
      "check_out",
      "status",
      "requested_at",
      "expires_at",
      "counterpart_contact"
    ],
    "properties": {
      "id": {
        "type": "string",
        "format": "uuid"
      },
      "host_id": {
        "type": "string",
        "format": "uuid"
      },
      "owner_id": {
        "type": "string",
        "format": "uuid"
      },
      "pet": {
        "$ref": "#/definitions/PetSnapshot"
      },
      "check_in": {
        "type": "string",
        "format": "date"
      },
      "check_out": {
        "type": "string",
        "format": "date"
      },
      "status": {
        "$ref": "#/definitions/BookingStatus"
      },
      "requested_at": {
        "type": "string",
        "format": "date-time"
      },
      "expires_at": {
        "type": "string",
        "format": "date-time",
        "description": "Когда запрос истечёт без ответа хоста; важно только при `requested`"
      },
      "counterpart_contact": {
        "oneOf": [
          {
            "type": "null"
          },
          {
            "$ref": "#/definitions/Contact"
          }
        ],
        "description": "Контакты другой стороны — только после подтверждения"
      },
      "host": {
        "$ref": "#/definitions/BookingHost"
      }
    }
  },
  "BookingCreate": {
    "type": "object",
    "additionalProperties": false,
    "required": [
      "host_id",
      "pet_id",
      "check_in",
      "check_out"
    ],
    "properties": {
      "host_id": {
        "type": "string",
        "format": "uuid"
      },
      "pet_id": {
        "type": "string",
        "format": "uuid"
      },
      "check_in": {
        "type": "string",
        "format": "date",
        "description": "Дата заезда; не в прошлом"
      },
      "check_out": {
        "type": "string",
        "format": "date",
        "description": "Дата выезда; период `[check_in, check_out)`, хотя бы одна ночь (И-1)"
      }
    }
  },
  "BookingDecisionCreate": {
    "type": "object",
    "additionalProperties": false,
    "required": [
      "result"
    ],
    "properties": {
      "result": {
        "type": "string",
        "enum": [
          "confirmed",
          "declined"
        ]
      }
    }
  },
  "BookingHost": {
    "type": "object",
    "description": "У кого живёт питомец — только открытые сведения из профиля хоста.\nДобавлено по требованию потребителя (ЛР 8): без них список броней\nтребовал запроса профиля на каждую бронь.\n",
    "required": [
      "display_name",
      "district",
      "price_per_night"
    ],
    "properties": {
      "display_name": {
        "type": "string"
      },
      "district": {
        "type": "string"
      },
      "price_per_night": {
        "type": "integer"
      }
    }
  },
  "BookingStatus": {
    "type": "string",
    "description": "`expired` вычисляется при чтении: запрос без ответа 48 часов (FR-13).\nНеизвестное значение клиент показывает как есть и не даёт действий с бронью.\n"
  },
  "CancellationCreate": {
    "type": "object",
    "additionalProperties": false,
    "properties": {
      "reason": {
        "type": "string",
        "maxLength": 1000
      }
    }
  },
  "Contact": {
    "type": "object",
    "required": [
      "display_name",
      "email"
    ],
    "properties": {
      "display_name": {
        "type": "string"
      },
      "email": {
        "type": "string",
        "format": "email"
      }
    }
  },
  "Credentials": {
    "type": "object",
    "additionalProperties": false,
    "required": [
      "email",
      "password"
    ],
    "properties": {
      "email": {
        "type": "string",
        "format": "email"
      },
      "password": {
        "type": "string",
        "writeOnly": true
      }
    }
  },
  "HostCreate": {
    "type": "object",
    "additionalProperties": false,
    "required": [
      "district",
      "price_per_night",
      "capacity"
    ],
    "properties": {
      "district": {
        "type": "string",
        "minLength": 1,
        "description": "Район из списка пилота (И-7)"
      },
      "price_per_night": {
        "type": "integer",
        "exclusiveMinimum": 0,
        "description": "Рублей за сутки, больше нуля (И-6)"
      },
      "capacity": {
        "type": "integer",
        "minimum": 1,
        "maximum": 10,
        "description": "Сколько питомцев одновременно (И-5)"
      },
      "about": {
        "type": "string",
        "maxLength": 2000
      }
    }
  },
  "HostOwnView": {
    "type": "object",
    "description": "Профиль глазами самого хоста — со статусом проверки (FR-12)",
    "required": [
      "id",
      "district",
      "price_per_night",
      "capacity",
      "photo_ids",
      "status",
      "rejection_reason"
    ],
    "properties": {
      "id": {
        "type": "string",
        "format": "uuid"
      },
      "district": {
        "type": "string"
      },
      "price_per_night": {
        "type": "integer"
      },
      "capacity": {
        "type": "integer"
      },
      "about": {
        "type": "string"
      },
      "photo_ids": {
        "type": "array",
        "items": {
          "type": "string",
          "format": "uuid"
        }
      },
      "status": {
        "$ref": "#/definitions/HostStatus"
      },
      "rejection_reason": {
        "type": [
          "string",
          "null"
        ],
        "description": "Есть только при `rejected` (И-8)"
      }
    }
  },
  "HostPublic": {
    "type": "object",
    "description": "Что видят все — без контактов и адреса (NFR-02)",
    "required": [
      "id",
      "district",
      "price_per_night",
      "capacity",
      "photo_ids",
      "rating",
      "reviews_count"
    ],
    "properties": {
      "id": {
        "type": "string",
        "format": "uuid"
      },
      "district": {
        "type": "string"
      },
      "price_per_night": {
        "type": "integer"
      },
      "capacity": {
        "type": "integer"
      },
      "about": {
        "type": "string"
      },
      "photo_ids": {
        "type": "array",
        "items": {
          "type": "string",
          "format": "uuid"
        }
      },
      "rating": {
        "type": [
          "number",
          "null"
        ],
        "minimum": 1,
        "maximum": 5,
        "description": "Средняя оценка; `null`, пока отзывов нет"
      },
      "reviews_count": {
        "type": "integer",
        "minimum": 0
      },
      "display_name": {
        "type": "string",
        "description": "Имя, под которым хост зарегистрирован; не контакт (NFR-02).\nДобавлено по требованию потребителя — клиентской части (ЛР 8).\n"
      }
    }
  },
  "HostSearchItem": {
    "description": "Хост в результатах поиска — со свободными местами на запрошенный период",
    "allOf": [
      {
        "$ref": "#/definitions/HostPublic"
      },
      {
        "type": "object",
        "properties": {
          "free_places": {
            "type": "integer",
            "minimum": 1,
            "description": "Сколько мест свободно в каждую ночь периода: вместимость минус\nсамая занятая ночь. Добавлено по требованию потребителя (ЛР 8).\n"
          }
        }
      }
    ]
  },
  "HostStatus": {
    "type": "string",
    "description": "Неизвестное значение клиент показывает как «на проверке»."
  },
  "HostVerification": {
    "type": "object",
    "required": [
      "id",
      "host",
      "submitted_at"
    ],
    "properties": {
      "id": {
        "type": "string",
        "format": "uuid"
      },
      "host": {
        "$ref": "#/definitions/HostOwnView"
      },
      "submitted_at": {
        "type": "string",
        "format": "date-time"
      }
    }
  },
  "NextCursor": {
    "type": [
      "string",
      "null"
    ],
    "description": "Курсор следующей страницы; `null` — страниц больше нет"
  },
  "Pet": {
    "type": "object",
    "required": [
      "id",
      "species",
      "breed",
      "weight_kg",
      "vaccinated_on"
    ],
    "properties": {
      "id": {
        "type": "string",
        "format": "uuid"
      },
      "species": {
        "$ref": "#/definitions/Species"
      },
      "breed": {
        "type": "string"
      },
      "weight_kg": {
        "type": "number"
      },
      "vaccinated_on": {
        "type": "string",
        "format": "date"
      },
      "notes": {
        "type": "string"
      }
    }
  },
  "PetCreate": {
    "type": "object",
    "additionalProperties": false,
    "required": [
      "species",
      "breed",
      "weight_kg",
      "vaccinated_on"
    ],
    "properties": {
      "species": {
        "$ref": "#/definitions/Species"
      },
      "breed": {
        "type": "string",
        "minLength": 1,
        "maxLength": 100
      },
      "weight_kg": {
        "type": "number",
        "exclusiveMinimum": 0,
        "maximum": 120,
        "description": "Больше нуля (И-10)"
      },
      "vaccinated_on": {
        "type": "string",
        "format": "date",
        "description": "Дата последней прививки; не в будущем"
      },
      "notes": {
        "type": "string",
        "maxLength": 2000
      }
    }
  },
  "PetSnapshot": {
    "type": "object",
    "description": "Снимок карточки на момент запроса брони; дальше не меняется (И-4)",
    "required": [
      "pet_id",
      "species",
      "breed",
      "weight_kg",
      "vaccinated_on"
    ],
    "properties": {
      "pet_id": {
        "type": "string",
        "format": "uuid"
      },
      "species": {
        "$ref": "#/definitions/Species"
      },
      "breed": {
        "type": "string"
      },
      "weight_kg": {
        "type": "number"
      },
      "vaccinated_on": {
        "type": "string",
        "format": "date"
      },
      "notes": {
        "type": "string"
      }
    }
  },
  "Photo": {
    "type": "object",
    "required": [
      "id",
      "content_type",
      "size_bytes",
      "uploaded_at"
    ],
    "properties": {
      "id": {
        "type": "string",
        "format": "uuid"
      },
      "content_type": {
        "type": "string",
        "enum": [
          "image/jpeg",
          "image/png"
        ]
      },
      "size_bytes": {
        "type": "integer",
        "maximum": 10485760
      },
      "uploaded_at": {
        "type": "string",
        "format": "date-time"
      }
    }
  },
  "PhotoUpload": {
    "type": "object",
    "required": [
      "file"
    ],
    "properties": {
      "file": {
        "type": "string",
        "contentMediaType": "application/octet-stream",
        "description": "JPEG или PNG, не больше 10 МБ"
      }
    }
  },
  "Problem": {
    "type": "object",
    "description": "Ошибка по RFC 9457",
    "required": [
      "type",
      "title",
      "status",
      "request_id"
    ],
    "properties": {
      "type": {
        "type": "string",
        "format": "uri"
      },
      "title": {
        "type": "string"
      },
      "status": {
        "type": "integer",
        "minimum": 400,
        "maximum": 599
      },
      "detail": {
        "type": "string"
      },
      "instance": {
        "type": "string",
        "format": "uri-reference"
      },
      "request_id": {
        "type": "string",
        "description": "То же, что в заголовке `X-Request-ID` и в журнале"
      }
    }
  },
  "Report": {
    "type": "object",
    "required": [
      "id",
      "booking_id",
      "photo_ids",
      "created_at"
    ],
    "properties": {
      "id": {
        "type": "string",
        "format": "uuid"
      },
      "booking_id": {
        "type": "string",
        "format": "uuid"
      },
      "comment": {
        "type": "string"
      },
      "photo_ids": {
        "type": "array",
        "minItems": 1,
        "maxItems": 10,
        "items": {
          "type": "string",
          "format": "uuid"
        }
      },
      "created_at": {
        "type": "string",
        "format": "date-time"
      }
    }
  },
  "ReportUpload": {
    "type": "object",
    "required": [
      "photos"
    ],
    "properties": {
      "comment": {
        "type": "string",
        "maxLength": 2000
      },
      "photos": {
        "type": "array",
        "minItems": 1,
        "maxItems": 10,
        "items": {
          "type": "string",
          "contentMediaType": "application/octet-stream"
        }
      }
    }
  },
  "Review": {
    "type": "object",
    "required": [
      "id",
      "booking_id",
      "rating",
      "created_at"
    ],
    "properties": {
      "id": {
        "type": "string",
        "format": "uuid"
      },
      "booking_id": {
        "type": "string",
        "format": "uuid"
      },
      "rating": {
        "type": "integer",
        "minimum": 1,
        "maximum": 5
      },
      "text": {
        "type": "string"
      },
      "created_at": {
        "type": "string",
        "format": "date-time"
      }
    }
  },
  "ReviewCreate": {
    "type": "object",
    "additionalProperties": false,
    "required": [
      "rating"
    ],
    "properties": {
      "rating": {
        "type": "integer",
        "minimum": 1,
        "maximum": 5
      },
      "text": {
        "type": "string",
        "maxLength": 2000
      }
    }
  },
  "Role": {
    "type": "string",
    "description": "Неизвестную роль клиент считает `user`."
  },
  "Species": {
    "type": "string",
    "description": "Неизвестный вид клиент показывает как «другое»."
  },
  "User": {
    "type": "object",
    "required": [
      "id",
      "email",
      "display_name",
      "role"
    ],
    "properties": {
      "id": {
        "type": "string",
        "format": "uuid"
      },
      "email": {
        "type": "string",
        "format": "email"
      },
      "display_name": {
        "type": "string"
      },
      "role": {
        "$ref": "#/definitions/Role"
      }
    }
  },
  "UserCreate": {
    "type": "object",
    "additionalProperties": false,
    "required": [
      "email",
      "password",
      "display_name"
    ],
    "properties": {
      "email": {
        "type": "string",
        "format": "email",
        "maxLength": 254
      },
      "password": {
        "type": "string",
        "minLength": 8,
        "maxLength": 128,
        "writeOnly": true,
        "description": "Не короче 8 символов (FR-11)"
      },
      "display_name": {
        "type": "string",
        "minLength": 1,
        "maxLength": 80
      }
    }
  },
  "ValidationProblem": {
    "allOf": [
      {
        "$ref": "#/definitions/Problem"
      },
      {
        "type": "object",
        "properties": {
          "errors": {
            "type": "array",
            "items": {
              "type": "object",
              "required": [
                "field",
                "message"
              ],
              "properties": {
                "field": {
                  "type": "string"
                },
                "message": {
                  "type": "string"
                }
              }
            }
          }
        }
      }
    ]
  },
  "VerificationDecision": {
    "type": "object",
    "required": [
      "host_id",
      "result",
      "reason",
      "decided_at"
    ],
    "properties": {
      "host_id": {
        "type": "string",
        "format": "uuid"
      },
      "result": {
        "type": "string",
        "enum": [
          "approved",
          "rejected"
        ]
      },
      "reason": {
        "type": [
          "string",
          "null"
        ]
      },
      "decided_at": {
        "type": "string",
        "format": "date-time"
      }
    }
  },
  "VerificationDecisionCreate": {
    "type": "object",
    "additionalProperties": false,
    "required": [
      "result"
    ],
    "properties": {
      "result": {
        "type": "string",
        "enum": [
          "approved",
          "rejected"
        ]
      },
      "reason": {
        "type": "string",
        "minLength": 1,
        "maxLength": 1000,
        "description": "Обязательна при `rejected` (И-8)"
      }
    },
    "if": {
      "properties": {
        "result": {
          "const": "rejected"
        }
      }
    },
    "then": {
      "required": [
        "reason"
      ]
    }
  }
};

export const operations = {
  "cancelBooking": {
    "$ref": "#/definitions/Booking"
  },
  "createBooking": {
    "$ref": "#/definitions/Booking"
  },
  "createHostProfile": {
    "$ref": "#/definitions/HostOwnView"
  },
  "createPet": {
    "$ref": "#/definitions/Pet"
  },
  "createReport": {
    "$ref": "#/definitions/Report"
  },
  "createReview": {
    "$ref": "#/definitions/Review"
  },
  "decideBooking": {
    "$ref": "#/definitions/Booking"
  },
  "decideHostVerification": {
    "$ref": "#/definitions/VerificationDecision"
  },
  "getBooking": {
    "$ref": "#/definitions/Booking"
  },
  "getHost": {
    "oneOf": [
      {
        "$ref": "#/definitions/HostPublic"
      },
      {
        "$ref": "#/definitions/HostOwnView"
      }
    ]
  },
  "issueToken": {
    "$ref": "#/definitions/AccessToken"
  },
  "listBookings": {
    "type": "object",
    "required": [
      "items",
      "next_cursor"
    ],
    "properties": {
      "items": {
        "type": "array",
        "items": {
          "$ref": "#/definitions/Booking"
        }
      },
      "next_cursor": {
        "$ref": "#/definitions/NextCursor"
      }
    }
  },
  "listHostReviews": {
    "type": "object",
    "required": [
      "items",
      "next_cursor"
    ],
    "properties": {
      "items": {
        "type": "array",
        "items": {
          "$ref": "#/definitions/Review"
        }
      },
      "next_cursor": {
        "$ref": "#/definitions/NextCursor"
      }
    }
  },
  "listHostVerifications": {
    "type": "object",
    "required": [
      "items",
      "next_cursor"
    ],
    "properties": {
      "items": {
        "type": "array",
        "items": {
          "$ref": "#/definitions/HostVerification"
        }
      },
      "next_cursor": {
        "$ref": "#/definitions/NextCursor"
      }
    }
  },
  "listPets": {
    "type": "object",
    "required": [
      "items",
      "next_cursor"
    ],
    "properties": {
      "items": {
        "type": "array",
        "items": {
          "$ref": "#/definitions/Pet"
        }
      },
      "next_cursor": {
        "$ref": "#/definitions/NextCursor"
      }
    }
  },
  "listReports": {
    "type": "object",
    "required": [
      "items",
      "next_cursor"
    ],
    "properties": {
      "items": {
        "type": "array",
        "items": {
          "$ref": "#/definitions/Report"
        }
      },
      "next_cursor": {
        "$ref": "#/definitions/NextCursor"
      }
    }
  },
  "refreshToken": {
    "$ref": "#/definitions/AccessToken"
  },
  "registerUser": {
    "$ref": "#/definitions/User"
  },
  "searchHosts": {
    "type": "object",
    "required": [
      "items",
      "next_cursor"
    ],
    "properties": {
      "items": {
        "type": "array",
        "items": {
          "$ref": "#/definitions/HostSearchItem"
        }
      },
      "next_cursor": {
        "$ref": "#/definitions/NextCursor"
      }
    }
  },
  "uploadHostPhoto": {
    "$ref": "#/definitions/Photo"
  }
};
